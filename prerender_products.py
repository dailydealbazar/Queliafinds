#!/usr/bin/env python3
"""Pre-render Quelia Finds product pages (free, build-time, no paid service).

Reads products.js (via node -> JSON), writes one static HTML file per product
into products/<slug>.html in BOTH site roots, with all content baked in:
title, meta/OG, canonical, Product JSON-LD, gallery, price, description,
specs, Buy Now link and related products. No JavaScript is needed to see the
content, so Googlebot, ChatGPT and link-preview bots all see the full page.

The static page reuses product.html's own header/footer and CSS so it looks
identical to the JS-rendered page. Interactive bits that need JS (theme
toggle, country selector, Buy Now click counting via ddb-live.js, thumbnail
swap) keep working through the same site scripts; content does not depend
on them.

Usage: python3 prerender_products.py [--root DIR] [--mirror DIR] [--only slug,slug,...]
With no --root, uses the current directory (the repo root when run by the
GitHub Actions deploy workflow). --mirror writes a second identical copy
(local use: keeps daily-deal-bazar-site/ and rebrand-build/ in sync).
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys

BASE_URL = "https://queliafinds.publicvm.com"
OUT_DIR = "products"


def load_products(site):
    src = os.path.join(site, "products.js")
    js = ("const fs=require('fs');"
          "const src=fs.readFileSync(%r,'utf8');"
          "eval(src.replace('const PRODUCTS','global.PRODUCTS'));"
          "fs.writeFileSync('/tmp/prerender-products.json',"
          " JSON.stringify(global.PRODUCTS));" % src)
    subprocess.run(["node", "-e", js], check=True)
    with open("/tmp/prerender-products.json") as f:
        return json.load(f)


def esc(s):
    return html.escape(str(s), quote=True)


def usd(price):
    return "$" + format(float(price), ",.2f")


def off_badge(p):
    old = p.get("oldPrice")
    if not old or old <= p["price"]:
        return ""
    pct = round((1 - p["price"] / old) * 100)
    return '<span class="p-off">-%d%%</span>' % pct


def price_html(p):
    old = ""
    if p.get("oldPrice"):
        old = "<s>%s</s>" % usd(p["oldPrice"])
    return "%s %s%s" % (usd(p["price"]), old, off_badge(p))


def static_url(slug):
    return "%s/products/%s.html" % (BASE_URL, slug)


def prefix_rel(text):
    """Rewrite root-relative references in a template chunk for products/."""
    out = text
    out = out.replace('href="./"', 'href="../"')
    out = out.replace('href="assets/', 'href="../assets/')
    out = out.replace('src="assets/', 'src="../assets/')
    out = out.replace('href="style.css', 'href="../style.css')
    out = out.replace('href="countries.js', 'href="../countries.js')
    out = out.replace('src="countries.js', 'src="../countries.js')
    for page in ("shop.html", "about.html", "faq.html", "contact.html",
                 "privacy.html", "terms.html", "affiliate-disclosure.html",
                 "trust.html"):
        out = out.replace('href="%s"' % page, 'href="../%s"' % page)
    out = out.replace('action="shop.html"', 'action="../shop.html"')
    return out


def build_page(p, by_id, products, template):
    slug = p["id"]
    url = static_url(slug)
    short = p["short"]
    desc = p.get("desc") or short
    # Day-21: first sentence of the description for the mobile snapshot.
    _dot = desc.find(". ")
    desc_one = desc[:_dot + 1] if _dot > 0 else desc
    # --- head ---
    head = template["head"]
    # Baked SEO tags replace the template's generic ones.
    head = re.sub(r'<title>.*?</title>',
                  lambda m: '<title>%s — Quelia Finds</title>' % esc(short), head, count=1)
    head = re.sub(r'<meta name="description" content="[^"]*">',
                  lambda m: '<meta name="description" content="%s">' %
                  esc(short + " — Quelia Finds. " + desc[:120]), head, count=1)
    head = re.sub(r'<meta property="og:url" content="[^"]*">',
                  '<meta property="og:url" content="%s">' % url, head, count=1)
    head = re.sub(r'<meta property="og:title" content="[^"]*">',
                  lambda m: '<meta property="og:title" content="%s — Quelia Finds">' % esc(short),
                  head, count=1)
    head = re.sub(r'<meta property="og:description" content="[^"]*">',
                  lambda m: '<meta property="og:description" content="%s">' % esc(desc[:160]),
                  head, count=1)
    head = re.sub(r'<meta property="og:image" content="[^"]*">',
                  lambda m: '<meta property="og:image" content="%s">' % esc(p["images"][0]),
                  head, count=1)
    head = re.sub(r'<link rel="canonical"[^>]*>',
                  '<link rel="canonical" href="%s">' % url, head, count=1)
    # Drop the Day-14 parse-time canonical script (canonical is baked now).
    head = re.sub(r'<script>\n/\* Day-14 traffic fix.*?\n</script>\n?', '',
                  head, count=1, flags=re.S)
    # Baked JSON-LD (same fields the JS version builds, url = static page).
    ld = {"@context": "https://schema.org", "@type": "Product",
          "name": short, "image": p["images"][0],
          "description": desc[:300], "category": p["categoryName"],
          "url": url,
          "offers": {"@type": "Offer", "url": p["link"],
                     "priceCurrency": "USD", "price": p["price"],
                     "availability": "https://schema.org/InStock"}}
    head = re.sub(r'<script type="application/ld\+json" id="productJsonLd"></script>',
                  lambda m: '<script type="application/ld+json">\n%s\n</script>' %
                  json.dumps(ld, ensure_ascii=False), head, count=1)
    head = prefix_rel(head)
    # --- detail (same markup the JS render builds) ---
    if p.get("video"):
        main_media = ('<video id="mainMedia" src="../%s" poster="%s" controls '
                      'muted loop playsinline preload="metadata"></video>') % (
                          esc(p["video"]), esc(p["poster"]))
        note = ("Hover or tap the video above to watch the product ad. "
                "All %d photos are shown in the gallery." % len(p["images"]))
    else:
        main_media = ('<img id="mainMedia" src="%s" alt="%s">') % (
            esc(p["images"][0]), esc(short))
        note = ("Tap a thumbnail below to view each photo. "
                "All %d photos are shown in the gallery." % len(p["images"]))
    thumbs = "".join(
        '<img src="%s" data-i="%d" class="%s" alt="Product photo %d">' % (
            esc(src), i, "active" if i == 0 else "", i + 1)
        for i, src in enumerate(p["images"]))
    rating = ('<div class="p-rating">★ %s</div>' % esc(p["rating"])) if p.get("rating") else ""
    badge = ('<span class="p-badge" style="position:static">%s</span>' % esc(p["badge"])) if p.get("badge") else ""
    specs = "".join("<tr><td>%s</td><td>%s</td></tr>" % (esc(s[0]), esc(s[1]))
                    for s in p.get("specs") or [])
    detail = """
<div class="pd-layout">
  <div class="pd-snap">
    <div class="pd-snap-name">%(name)s</div>
    <div class="pd-price">%(price)s</div>
    <p class="pd-snap-one">%(desc_one)s</p>
    <a class="pd-buy" href="%(link)s" data-affiliate-link="true" data-product-name="%(name)s" target="_blank" rel="sponsored noopener">BUY NOW →</a>
  </div>
  <div class="pd-gallery">
    %(main_media)s
    <div class="pd-thumbs">
      %(thumbs)s
    </div>
    <p class="pd-note">%(note)s</p>
  </div>
  <div class="pd-info">
    %(badge)s
    <h1>%(name)s</h1>
    <div id="pdPriceWrap"><div class="pd-price">%(price)s</div></div>
    %(rating)s
    <div class="pd-meta">Category: <a href="../shop.html?cat=%(cat)s">%(catname)s</a></div>
    <p class="pd-desc">%(desc)s</p>
    <table class="pd-specs">
      %(specs)s
    </table>
    <a class="pd-buy" href="%(link)s" data-affiliate-link="true" data-product-name="%(name)s" target="_blank" rel="sponsored noopener">BUY NOW →</a>
    <button class="pd-copy" onclick="copyStaticLink('%(url)s', this)">🔗 Copy Link</button>
    <p class="aff-note">Affiliate link — if you buy through it, we may earn a small commission at no extra cost to you. <a href="../affiliate-disclosure.html">Learn more</a>.</p>
    <div class="delivery-box"><h4>Delivery</h4><p>Delivery: ships from the AliExpress seller — estimated delivery varies by country (check on AliExpress). Buyer Protection applies. Payment is made on AliExpress — no Cash on Delivery.</p></div>
    <div class="pd-trust"><span>🔒 Secure checkout on AliExpress</span><span>🛡️ Buyer Protection</span><span>⭐ Real reviews on AliExpress</span></div>
    <div class="ship-box"><h4>Shipping &amp; Returns</h4><p>This product is sold and shipped by the AliExpress seller. Shipping cost, delivery time and returns follow the seller's policy on the AliExpress product page — please check them there before you buy. <a href="%(link)s" data-affiliate-link="true" data-product-name="%(name)s" target="_blank" rel="sponsored noopener">See shipping details &amp; real customer reviews on AliExpress →</a></p></div>
    <p class="pd-note">This is an affiliate website. Buying opens the product on AliExpress — your order, payment, shipping and delivery are handled by AliExpress and the seller. We do not sell products directly and there is no checkout on this website.</p>
  </div>
</div>""" % {"main_media": main_media, "thumbs": thumbs, "note": note,
             "badge": badge, "name": esc(p["name"]), "price": price_html(p),
             "rating": rating, "cat": esc(p["category"]),
             "catname": esc(p["categoryName"]), "desc": esc(desc),
             "desc_one": esc(desc_one),
             "specs": specs, "link": esc(p["link"]), "url": url}
    # --- related: up to 8 same-category, then fill from the rest ---
    same = [x for x in products if x["id"] != slug and x["category"] == p["category"]]
    others = [x for x in products if x["id"] != slug and x["category"] != p["category"]]
    rel = (same + others)[:8]
    cards = []
    for x in rel:
        cards.append("""
<article class="p-card">
  <a class="p-media" href="../products/%(id)s.html"><img src="%(img)s" alt="%(short)s" loading="lazy"></a>
  <div class="p-body">
    <h3><a href="../products/%(id)s.html">%(short)s</a></h3>
    <div class="p-cat">%(catname)s</div>
    <div class="p-price">%(price)s</div>
    <a class="p-buy" href="%(link)s" data-affiliate-link="true" data-product-name="%(short)s" target="_blank" rel="sponsored noopener">Buy Now →</a>
    <button class="p-copy" onclick="copyStaticLink('%(url)s', this)">🔗 Copy Link</button>
  </div>
</article>""" % {"id": esc(x["id"]), "img": esc(x["images"][0]),
                 "short": esc(x["short"]), "catname": esc(x["categoryName"]),
                 "price": price_html(x), "link": esc(x["link"]),
                 "url": static_url(x["id"])})
    images_json = json.dumps(p["images"])
    scripts = """
<script>
function copyStaticLink(url, btn) {
  var done = function () { var t = btn.dataset.label || btn.textContent; btn.dataset.label = t; btn.textContent = "✓ Copied!"; setTimeout(function () { btn.textContent = t; }, 2000); };
  var fallback = function () { var ta = document.createElement("textarea"); ta.value = url; ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select(); try { document.execCommand("copy"); done(); } catch (e) {} document.body.removeChild(ta); };
  if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(url).then(done).catch(fallback); }
  else fallback();
}
document.querySelectorAll(".pd-thumbs img").forEach(function (img) {
  img.addEventListener("click", function () {
    document.querySelectorAll(".pd-thumbs img").forEach(function (x) { x.classList.remove("active"); });
    img.classList.add("active");
    var src = %(images_json)s[parseInt(img.dataset.i)];
    var im = document.createElement("img");
    im.id = "mainMedia"; im.src = src; im.alt = %(short_json)s;
    document.getElementById("mainMedia").replaceWith(im);
  });
});
</script>
</body>
</html>""" % {"images_json": images_json, "short_json": json.dumps(short)}
    header = prefix_rel(template["header"])
    footer = prefix_rel(template["footer"])
    page = ("<!DOCTYPE html>\n<html lang=\"en\">\n%s\n<body>\n%s\n\n"
            "<div class=\"wrap\">\n"
            "<div class=\"crumb\" style=\"margin-top:24px\"><a href=\"../\">Home</a> → "
            "<a href=\"../shop.html\">Shop</a> → <span id=\"crumbName\">%s</span></div>\n"
            "<div id=\"detail\">%s</div>\n"
            "<h2 style=\"color:#14243A;margin-top:8px\">Related Products</h2>\n"
            "<div class=\"product-grid\" id=\"related\">%s</div>\n"
            "</div>\n\n%s\n%s") % (
        head, header, esc(short), detail, "".join(cards), footer, scripts)
    return page


def extract_template(site):
    with open(os.path.join(site, "product.html")) as f:
        t = f.read()
    head = t[t.index("<head>"):t.index("</head>") + len("</head>")]
    header = t[t.index('<header class="topbar">'):t.index("</header>") + len("</header>")]
    footer = t[t.index("<footer>"):t.index("</footer>") + len("</footer>")]
    return {"head": head, "header": header, "footer": footer}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.getcwd())
    ap.add_argument("--mirror", default=None)
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    only = set(args.only.split(",")) if args.only else None
    roots = [args.root]
    if args.mirror:
        roots.append(args.mirror)
    products = load_products(roots[0])
    by_id = {p["id"]: p for p in products}
    if len(by_id) != len(products):
        sys.exit("ERROR: duplicate product ids")
    template = extract_template(roots[0])
    todo = [p for p in products if only is None or p["id"] in only]
    for site in roots:
        outdir = os.path.join(site, OUT_DIR)
        os.makedirs(outdir, exist_ok=True)
        for p in todo:
            if not re.fullmatch(r"[a-z0-9][a-z0-9\-]*", p["id"]):
                sys.exit("ERROR: bad slug %r" % p["id"])
            page = build_page(p, by_id, products, template)
            with open(os.path.join(outdir, p["id"] + ".html"), "w") as f:
                f.write(page)
    print("wrote %d static pages in %d root(s) (total products %d)"
          % (len(todo), len(roots), len(products)))


if __name__ == "__main__":
    main()
