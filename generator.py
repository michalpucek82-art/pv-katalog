import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

BASE = "https://profivzdelavanie.sk"
FOTO_URL = "https://wcm.prod.pp.sk/media/people/{}"
UA = "Mozilla/5.0 (compatible; PV-MetaKatalogBot)"
KATEGORIE = {
    "Dane a účtovníctvo": "dane",
    "Mzdy a personalistika": "mzdy",
    "Verejná správa": "verejna_sprava",
}
PREFIXY = ("Online školenie:", "Zážitkové školenie:", "Prezenčné školenie:", "Školenie:", "Konferencia:")
UTM = "utm_source=facebook&utm_medium=paid_social&utm_campaign=mp_SALES_okruhy&utm_content=katalog"
STLPCE = ["id", "item_group_id", "title", "description", "availability", "condition", "price", "link",
          "image_link", "brand", "custom_label_0", "custom_label_1", "custom_label_2", "custom_label_3"]

ROOT = os.path.dirname(os.path.abspath(__file__))


def stiahni(url, binarne=False, pokusy=3):
    for i in range(pokusy):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            return data if binarne else data.decode("utf-8", errors="replace")
        except Exception as e:
            if i == pokusy - 1:
                print(f"CHYBA {url}: {e}", file=sys.stderr)
                return None
            time.sleep(2 * (i + 1))


def next_data(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html or "", re.S)
    return json.loads(m.group(1))["props"]["pageProps"] if m else None


def zoznam(query):
    out, videne, strana = [], set(), 1
    while strana <= 30:
        pp = next_data(stiahni(f"{BASE}/skolenia?{query}strana={strana}"))
        tr = (pp or {}).get("trainings") or []
        nove = [t for t in tr if t["course"]["_key"] not in videne]
        if not nove:
            break
        for t in nove:
            videne.add(t["course"]["_key"])
            out.append(t)
        strana += 1
    return out, pp


def zber_kurzov():
    vsetky, pp = zoznam("")
    kurzy = {t["course"]["_key"]: {"slug": t["course"]["slug"], "okruhy": set(), "skolstvo": False} for t in vsetky}
    for t in vsetky:
        if any((g.get("title") or "") == "Školstvo" for g in t.get("tags") or []):
            kurzy[t["course"]["_key"]]["skolstvo"] = True
    for kat in (pp or {}).get("categoryFilters") or []:
        okruh = KATEGORIE.get(kat.get("name", "").strip())
        if not okruh:
            continue
        clenovia, _ = zoznam(f"kategoria={kat['_key']}&")
        for t in clenovia:
            k = t["course"]["_key"]
            kurzy.setdefault(k, {"slug": t["course"]["slug"], "okruhy": set(), "skolstvo": False})["okruhy"].add(okruh)
    return kurzy


SKOLA = re.compile(r"skol|ucitel|pedagog|ziak|materske|riaditel")


def hlavny_okruh(kurzy):
    for k in kurzy.values():
        o = k["okruhy"]
        if len(o) >= 3 or not o:
            k["hlavny"] = "ine"
        elif "mzdy" in o:
            k["hlavny"] = "mzdy"
        elif "dane" in o:
            k["hlavny"] = "dane"
        elif k["skolstvo"] and SKOLA.search(k["slug"]):
            k["hlavny"] = "skolstvo"
        else:
            k["hlavny"] = "verejna_sprava"


def cisty_nazov(nazov):
    nazov = re.sub(r"[   ]", " ", nazov)
    for p in PREFIXY:
        if nazov.startswith(p):
            return nazov[len(p):].strip()
    return nazov.strip()


def format_kurzu(nazov, online):
    if nazov.startswith("Zážitkové"):
        return "zazitkove"
    return "online" if online else "prezencne"


def datum_text(dni):
    dni = sorted(set(dni))
    if len(dni) == 1:
        d = dni[0]
        return f"{d.day}. {d.month}. {d.year}"
    a, b = dni[0], dni[-1]
    if a.month == b.month:
        return f"{a.day}. až {b.day}. {b.month}. {b.year}"
    return f"{a.day}. {a.month}. až {b.day}. {b.month}. {b.year}"


def naliehavost(dni_do):
    if dni_do <= 21:
        return "do_14_dni"
    if dni_do <= 56:
        return "do_30_dni"
    return "nad_30_dni"


def meno_lektora(p):
    t = p.get("titles") or {}
    casti = [t.get("before_name"), p.get("name"), p.get("surname")]
    meno = " ".join(x.strip() for x in casti if x and x.strip())
    if t.get("after_name"):
        meno += ", " + t["after_name"].strip()
    return meno


def detail(kurz, teraz):
    html = stiahni(f"{BASE}/skolenie/{kurz['slug']}")
    pp = next_data(html)
    if not pp or not pp.get("training"):
        return None
    tr = pp["training"]
    c = tr["course"]
    if c.get("state") != 1:
        return None
    buduce = []
    for d in tr.get("dates") or []:
        if (d.get("date") or {}).get("state") == 2:
            continue
        od = (d.get("date") or {}).get("from")
        if not od:
            continue
        dt = datetime.fromisoformat(od.replace("Z", "+00:00"))
        if dt > teraz:
            buduce.append((dt, d))
    if not buduce:
        return None
    buduce.sort(key=lambda x: x[0])
    prvy_dt, prvy = buduce[0]
    vstupenky = []
    for m in prvy.get("modules") or []:
        karta = (m.get("eso9") or {}).get("stock_card")
        if m.get("type") == 0 and karta:
            vstupenky.append({"id": karta, "cena": m.get("price_with_vat") or m.get("price"), "bez_dph": m.get("price")})
    if not vstupenky:
        return None
    lektori = [l.get("person") or {} for l in tr.get("lecturers") or []]
    og = re.search(r'<meta property="og:description" content="([^"]*)"', html)
    popis = (c.get("seo") or {}).get("description") or (og.group(1) if og else "")
    dni = [x[0].astimezone().date() for x in buduce if x[1] is prvy or (x[0] - prvy_dt).days < 3]
    return {
        "key": c["_key"],
        "nazov": cisty_nazov(c["title"]),
        "format": format_kurzu(c["title"], prvy.get("isOnline")),
        "popis": re.sub(r"\s+", " ", popis).strip()[:5000],
        "link": f"{BASE}/skolenie/{kurz['slug']}?{UTM}",
        "datum": datum_text(dni),
        "dni_do": (prvy_dt - teraz).days,
        "lektor": ", ".join(meno_lektora(p) for p in lektori[:2] if p),
        "foto": next((p.get("photo") for p in lektori if p.get("photo")), None),
        "vstupenky": vstupenky,
        "bez_dph": min((v["bez_dph"] for v in vstupenky if v["bez_dph"] is not None), default=None),
        "okruh": kurz["hlavny"],
    }


def pismo(sablona, druh, velkost):
    zadane = sablona["pisma"].get(druh) or ""
    kandidati = [
        zadane if os.path.isabs(zadane) else os.path.join(ROOT, zadane),
        os.path.join(ROOT, os.path.basename(zadane)),
        os.path.join(ROOT, "fonty", os.path.basename(zadane)),
        sablona["pisma"].get("zaloha_" + druh, ""),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if druh == "tucne" else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for cesta in kandidati:
        if cesta and os.path.isfile(cesta):
            return ImageFont.truetype(cesta, velkost)
    return ImageFont.load_default(velkost)


def zalom(draw, text, font, sirka):
    riadky, riadok = [], ""
    for slovo in text.split():
        skusba = (riadok + " " + slovo).strip()
        if draw.textlength(skusba, font=font) <= sirka:
            riadok = skusba
        else:
            if riadok:
                riadky.append(riadok)
            riadok = slovo
    if riadok:
        riadky.append(riadok)
    return riadky


def pozadie(sablona, okruh):
    w, h = sablona["rozmer"]
    cesta = os.path.join(ROOT, sablona["pozadie"].get(okruh, sablona["pozadie"]["ine"]))
    if os.path.exists(cesta):
        return Image.open(cesta).convert("RGBA").resize((w, h))
    f = sablona["farby"]
    img = Image.new("RGBA", (w, h), f["pozadie"])
    ziara = Image.new("L", (w, h), 0)
    ImageDraw.Draw(ziara).ellipse((int(w * 0.45), -int(h * 0.55), int(w * 1.45), int(h * 0.45)), fill=255)
    ziara = ziara.filter(ImageFilter.GaussianBlur(w // 6))
    img.paste(Image.new("RGBA", (w, h), f["ziara"]), (0, 0), ziara)
    return img


def logo(sablona):
    l = sablona["logo"]
    for cesta in (os.path.join(ROOT, l["subor"]), os.path.join(ROOT, os.path.basename(l["subor"]))):
        if os.path.isfile(cesta):
            img = Image.open(cesta).convert("RGBA")
            return img.resize((l["sirka"], round(img.height * l["sirka"] / img.width)), Image.LANCZOS)
    return None


def foto_kruh(foto_id, priemer, okraj, cache):
    cesta = os.path.join(cache, f"{foto_id}.png")
    if not os.path.exists(cesta):
        data = stiahni(FOTO_URL.format(foto_id), binarne=True)
        if not data:
            return None
        with open(cesta, "wb") as f:
            f.write(data)
    q = 4
    img = Image.open(cesta).convert("RGBA")
    img = ImageOps.fit(img, (priemer * q, priemer * q), Image.LANCZOS, centering=(0.5, 0.3))
    vonkajsi = priemer + 2 * okraj
    tien = 24
    velky = Image.new("RGBA", (vonkajsi * q, vonkajsi * q), (255, 255, 255, 0))
    kruh = Image.new("L", velky.size, 0)
    ImageDraw.Draw(kruh).ellipse((0, 0, vonkajsi * q - 1, vonkajsi * q - 1), fill=255)
    velky.paste(Image.new("RGBA", velky.size, "#ffffff"), (0, 0), kruh)
    maska = Image.new("L", img.size, 0)
    ImageDraw.Draw(maska).ellipse((0, 0, priemer * q - 1, priemer * q - 1), fill=255)
    velky.paste(img, (okraj * q, okraj * q), maska)
    maly = velky.resize((vonkajsi, vonkajsi), Image.LANCZOS)
    out = Image.new("RGBA", (vonkajsi + 2 * tien, vonkajsi + 2 * tien), (0, 0, 0, 0))
    st = Image.new("L", out.size, 0)
    ImageDraw.Draw(st).ellipse((tien, tien + 6, tien + vonkajsi, tien + vonkajsi + 6), fill=60)
    st = st.filter(ImageFilter.GaussianBlur(10))
    out.paste(Image.new("RGBA", out.size, (0, 0, 0, 255)), (0, 0), st)
    out.alpha_composite(maly, (tien, tien))
    return out, tien


def skrat(d, text, font, sirka):
    if d.textlength(text, font=font) <= sirka:
        return text
    while text and d.textlength(text + "…", font=font) > sirka:
        text = text[:-1]
    return text.rstrip(" ,") + "…"


def hladko(img, box, kresli, q=4):
    x0, y0, x1, y1 = box
    w, h = x1 - x0 + 4, y1 - y0 + 4
    vrstva = Image.new("RGBA", (w * q, h * q), (0, 0, 0, 0))
    kresli(ImageDraw.Draw(vrstva), q, 2 * q)
    img.alpha_composite(vrstva.resize((w, h), Image.LANCZOS), (x0 - 2, y0 - 2))


def cenovy_label(img, k, sablona):
    c = sablona.get("cenovy_label") or {}
    cena = k.get("bez_dph")
    if cena is None or float(cena) not in [float(x) for x in c.get("ceny_bez_dph", [])]:
        return
    w = img.width
    d = ImageDraw.Draw(img)
    fc = pismo(sablona, "tucne", c["velkost"])
    fm = pismo(sablona, "normal", c["velkost_male"])
    hlavny = f"{float(cena):g} €".replace(".", ",")
    vedlajsi = c["text_male"]
    medzera = c["medzera"]
    sirka = c["odsadenie_vlavo"] + int(d.textlength(hlavny, font=fc)) + medzera + int(d.textlength(vedlajsi, font=fm)) + c["odsadenie_vpravo"]
    vyska = c["vyska"]
    x0, y0 = w - sirka, c["y"]
    q = 4
    r = vyska * q // 2

    def tvar(posun=0):
        m = Image.new("L", (sirka * q + r, vyska * q), 0)
        ImageDraw.Draw(m).rounded_rectangle((posun * q, 0, sirka * q + r, vyska * q - 1), radius=r, fill=255)
        return m

    plna = tvar()
    vnutro = tvar(c["linka"])
    prechod = Image.new("RGBA", plna.size)
    zac, kon = Image.new("RGBA", (1, 1), c["farba_zaciatok"]).getpixel((0, 0)), Image.new("RGBA", (1, 1), c["farba_koniec"]).getpixel((0, 0))
    pd = ImageDraw.Draw(prechod)
    for x in range(plna.width):
        t = x / max(1, plna.width - 1)
        pd.line((x, 0, x, plna.height), fill=tuple(round(zac[i] + (kon[i] - zac[i]) * t) for i in range(4)))
    vrstva = Image.new("RGBA", plna.size, (0, 0, 0, 0))
    vrstva.paste(Image.new("RGBA", plna.size, c["farba_linka"]), (0, 0), plna)
    vrstva.paste(prechod, (0, 0), vnutro)
    vrstva = vrstva.resize((plna.width // q, vyska), Image.LANCZOS)

    tien = Image.new("L", (w, img.height), 0)
    ImageDraw.Draw(tien).rounded_rectangle((x0, y0 + c["tien_posun"], w + vyska, y0 + vyska + c["tien_posun"]), radius=vyska // 2, fill=c["tien_sila"])
    tien = tien.filter(ImageFilter.GaussianBlur(c["tien_rozmazanie"]))
    img.paste(Image.new("RGBA", img.size, c["tien_farba"]), (0, 0), tien)
    img.alpha_composite(vrstva.crop((0, 0, sirka, vyska)), (x0, y0))

    stred = y0 + vyska // 2
    tx = x0 + c["odsadenie_vlavo"]
    d.text((tx, stred + c["velkost"] * 0.36), hlavny, font=fc, fill=c["farba_text"], anchor="ls")
    tx += int(d.textlength(hlavny, font=fc)) + medzera
    d.text((tx, stred + c["velkost"] * 0.36), vedlajsi, font=fm, fill=c["farba_male"], anchor="ls")


def kratky_nazov(nazov, minimum):
    casti = re.split(r"\s[–-]\s", nazov, maxsplit=1)
    return casti[0].strip() if len(casti) > 1 and len(casti[0].strip()) >= minimum else nazov


def zalom_nazov(d, text, font, sirka):
    text = re.sub(r"(\d\.)\s(?=\d)", "\\1\u00a0", text)
    return [r.replace("\u00a0", " ") for r in zalom(d, text, font, sirka)]


def je_silueta(foto_id, cache):
    cesta = os.path.join(cache, f"{foto_id}.png")
    if not os.path.exists(cesta):
        return False
    im = Image.open(cesta).convert("RGB").resize((64, 64))
    px = list(im.getdata())
    return sum(1 for r, g, b in px if max(r, g, b) - min(r, g, b) > 18) / len(px) < 0.02


def iniciala_kruh(meno, priemer, okraj, sablona, farby):
    casti = [c for c in re.sub(r",.*$", "", meno).split() if not c.endswith(".")]
    pismena = "".join(c[0] for c in casti[-2:]).upper() or "PV"
    q = 4
    vonkajsi = priemer + 2 * okraj
    tien = 24
    velky = Image.new("RGBA", (vonkajsi * q, vonkajsi * q), (0, 0, 0, 0))
    dd = ImageDraw.Draw(velky)
    dd.ellipse((0, 0, vonkajsi * q - 1, vonkajsi * q - 1), fill="#ffffff")
    dd.ellipse((okraj * q, okraj * q, (okraj + priemer) * q - 1, (okraj + priemer) * q - 1), fill=farby["iniciala_vypln"])
    maly = velky.resize((vonkajsi, vonkajsi), Image.LANCZOS)
    ImageDraw.Draw(maly).text((vonkajsi // 2, vonkajsi // 2), pismena, font=pismo(sablona, "tucne", int(priemer * 0.34)), fill=farby["iniciala_text"], anchor="mm")
    out = Image.new("RGBA", (vonkajsi + 2 * tien, vonkajsi + 2 * tien), (0, 0, 0, 0))
    st = Image.new("L", out.size, 0)
    ImageDraw.Draw(st).ellipse((tien, tien + 6, tien + vonkajsi, tien + vonkajsi + 6), fill=60)
    st = st.filter(ImageFilter.GaussianBlur(10))
    out.paste(Image.new("RGBA", out.size, (0, 0, 0, 255)), (0, 0), st)
    out.alpha_composite(maly, (tien, tien))
    return out, tien


def vyrenderuj(k, sablona, cache):
    img = pozadie(sablona, k["okruh"])
    d = ImageDraw.Draw(img)
    w = img.width
    r = sablona["rozlozenie"]
    f = sablona["farby"]
    t = sablona["texty"]

    n = r["nazov"]
    text = kratky_nazov(k["nazov"], n["skratit_od_znakov"])
    velkost = n["velkost"]
    while True:
        fn = pismo(sablona, "tucne", velkost)
        riadky = zalom_nazov(d, text, fn, n["sirka"])
        vyska_riadku = int(velkost * n["riadkovanie"])
        if len(riadky) * vyska_riadku <= n["vyska"] or velkost <= n["velkost_min"]:
            break
        velkost -= 2
    while len(riadky) * vyska_riadku > n["vyska"] and len(riadky) > 1:
        riadky = riadky[:-1]
        riadky[-1] = riadky[-1].rstrip(",;:") + "…"
    y = n["y"] + (n["vyska"] - len(riadky) * vyska_riadku) // 2
    for riadok in riadky:
        d.text((w // 2, y + vyska_riadku // 2), riadok, font=fn, fill=f["text"], anchor="mm")
        y += vyska_riadku

    fo = r["foto"]
    karta_y = r["karta"]["y"]
    kruh = None
    if k["lektor"]:
        if k["foto"]:
            kruh = foto_kruh(k["foto"], fo["priemer"], fo["okraj"], cache)
            if kruh and je_silueta(k["foto"], cache):
                kruh = None
        if not kruh:
            kruh = iniciala_kruh(k["lektor"], fo["priemer"], fo["okraj"], sablona, f)
        obr, tien = kruh
        img.alpha_composite(obr, (w // 2 - (fo["priemer"] + 2 * fo["okraj"]) // 2 - tien, fo["y"] - tien))
    else:
        karta_y = r["karta"]["y_bez_lektora"]

    c = r["karta"]
    ff = pismo(sablona, "normal", c["velkost_format"])
    fl = pismo(sablona, "tucne", c["velkost_lektor"])
    fd = pismo(sablona, "tucne", c["velkost_datum"])
    format_text = t[k["format"]]
    lektor = skrat(d, k["lektor"], fl, c["max_sirka"] - 2 * c["odsadenie_x"]) if k["lektor"] else ""
    ikona = c["velkost_format"]
    sirka_formatu = ikona + 12 + d.textlength(format_text, font=ff)
    obsah = max(sirka_formatu, d.textlength(lektor, font=fl) if lektor else 0, d.textlength(k["datum"], font=fd))
    sirka = int(max(c["min_sirka"], obsah + 2 * c["odsadenie_x"]))
    riadky_karty = [("f", c["velkost_format"])] + ([("l", c["velkost_lektor"])] if lektor else []) + [("d", c["velkost_datum"])]
    vyska = c["odsadenie_hore"] + c["odsadenie_dole"] + sum(int(v * c["riadkovanie"]) for _, v in riadky_karty)
    x0 = w // 2 - sirka // 2
    tien = Image.new("L", img.size, 0)
    ImageDraw.Draw(tien).rounded_rectangle((x0, karta_y + 12, x0 + sirka, karta_y + vyska + 12), radius=c["zaoblenie"], fill=c["tien_sila"])
    tien = tien.filter(ImageFilter.GaussianBlur(18))
    img.paste(Image.new("RGBA", img.size, c["tien_farba"]), (0, 0), tien)
    hladko(img, (x0, karta_y, x0 + sirka, karta_y + vyska), lambda dd, q, o: dd.rounded_rectangle((o, o, o + sirka * q, o + vyska * q), radius=c["zaoblenie"] * q, fill="#ffffff", outline=c["okraj"], width=3 * q))

    y = karta_y + c["odsadenie_hore"]
    for druh, v in riadky_karty:
        stred = y + int(v * c["riadkovanie"]) // 2
        if druh == "f":
            x = w // 2 - int(sirka_formatu) // 2
            rr = ikona // 2

            def play(dd, q, o, rr=rr):
                dd.ellipse((o, o, o + 2 * rr * q, o + 2 * rr * q), fill=f["tlacidlo"])
                cx, cy = o + rr * q, o + rr * q
                dd.polygon([(cx - rr * q * 0.3, cy - rr * q * 0.45), (cx - rr * q * 0.3, cy + rr * q * 0.45), (cx + rr * q * 0.5, cy)], fill="#ffffff")

            hladko(img, (x, stred - rr, x + 2 * rr, stred + rr), play)
            d.text((x + ikona + 12, stred), format_text, font=ff, fill=c["farba_format"], anchor="lm")
        elif druh == "l":
            d.text((w // 2, stred), lektor, font=fl, fill=f["text"], anchor="mm")
        else:
            d.text((w // 2, stred), k["datum"], font=fd, fill=f["akcent"], anchor="mm")
        y += int(v * c["riadkovanie"])

    cenovy_label(img, k, sablona)
    return img.convert("RGB")


def nahlad(cesty, ciel, stlpce=5, velkost=300):
    riadky = (len(cesty) + stlpce - 1) // stlpce
    plocha = Image.new("RGB", (stlpce * velkost, max(1, riadky) * velkost), "white")
    for i, c in enumerate(cesty):
        plocha.paste(Image.open(c).resize((velkost, velkost)), ((i % stlpce) * velkost, (i // stlpce) * velkost))
    plocha.save(ciel, quality=85)


def galeria(polozky, ciel):
    karty = "".join(
        f'<figure><a href="img/{p["key"]}.png?v={p["verzia"]}"><img src="img/{p["key"]}.png?v={p["verzia"]}" loading="lazy"></a>'
        f'<figcaption><b>{p["okruh"]}</b> · {p["datum"]}<br>{p["nazov"]}</figcaption></figure>'
        for p in sorted(polozky, key=lambda x: (x["okruh"], x["dni_do"]))
    )
    html = (
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>PV katalóg</title><style>body{font-family:system-ui;margin:16px;background:#f4f4f5}"
        "main{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:14px}"
        "figure{margin:0;background:#fff;padding:8px;border-radius:6px}img{width:100%;display:block}"
        "figcaption{font-size:12px;margin-top:6px}</style>"
        f"<h1>PV katalóg · {len(polozky)} školení · <a href='feed.csv'>feed.csv</a></h1><main>{karty}</main>"
    )
    with open(ciel, "w", encoding="utf-8") as f:
        f.write(html)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "out"))
    ap.add_argument("--base-url", default="https://DOPLNIT.github.io/pv-katalog/")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--nahlad", action="store_true")
    ap.add_argument("--minimum", type=int, default=30)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    sablona = json.load(open(os.path.join(ROOT, "sablona.json"), encoding="utf-8"))
    os.makedirs(os.path.join(a.out, "img"), exist_ok=True)
    cache = os.path.join(a.out, ".foto")
    os.makedirs(cache, exist_ok=True)
    teraz = datetime.now(timezone.utc)

    kurzy = zber_kurzov()
    hlavny_okruh(kurzy)
    print(f"Kurzov v katalógu: {len(kurzy)}")

    riadky, obrazky, polozky = [], [], []
    for i, kurz in enumerate(kurzy.values()):
        if a.limit and len(obrazky) >= a.limit:
            break
        k = detail(kurz, teraz)
        if not k:
            continue
        maly = k["nazov"].lower()
        if any(s.lower() in maly for s in sablona.get("vylucit_ak_nazov_obsahuje", [])):
            print(f"  VYLÚČENÉ   {k['nazov'][:70]}")
            continue
        for s, okruh in sablona.get("prepis_okruhu", {}).items():
            if s.lower() in maly:
                k["okruh"] = okruh
                break
        cesta = os.path.join(a.out, "img", f"{k['key']}.png")
        vyrenderuj(k, sablona, cache).save(cesta, optimize=True)
        with open(cesta, "rb") as f:
            k["verzia"] = hashlib.md5(f.read()).hexdigest()[:8]
        obrazky.append(cesta)
        polozky.append(k)
        for v in k["vstupenky"]:
            if v["cena"] is None:
                continue
            riadky.append({
                "id": v["id"],
                "item_group_id": k["key"],
                "title": k["nazov"][:200],
                "description": k["popis"] or k["nazov"],
                "availability": "in stock",
                "condition": "new",
                "price": f"{float(v['cena']):.2f} EUR",
                "link": k["link"],
                "image_link": a.base_url.rstrip("/") + f"/img/{k['key']}.png?v={k['verzia']}",
                "brand": "Profivzdelávanie",
                "custom_label_0": "okruh_hlavny_" + k["okruh"],
                "custom_label_1": naliehavost(k["dni_do"]),
                "custom_label_2": k["format"],
                "custom_label_3": k["datum"],
            })
        print(f"  {k['okruh']:15} {k['datum']:22} {k['nazov'][:70]}")

    if not a.limit and len(polozky) < a.minimum:
        print(f"CHYBA: len {len(polozky)} školení (minimum {a.minimum}), feed sa neprepíše")
        sys.exit(1)

    with open(os.path.join(a.out, "feed.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=STLPCE)
        w.writeheader()
        w.writerows(riadky)
    galeria(polozky, os.path.join(a.out, "index.html"))
    if a.nahlad and obrazky:
        nahlad(obrazky, os.path.join(a.out, "nahlad.jpg"))
    print(f"Hotovo: {len(obrazky)} obrázkov, {len(riadky)} riadkov feedu -> {a.out}")


if __name__ == "__main__":
    main()
