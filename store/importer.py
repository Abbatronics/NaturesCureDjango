import csv, io, zipfile
from decimal import Decimal, InvalidOperation
from django.core.files.base import ContentFile
from django.utils.text import slugify
from .models import Category, Product, ProductVariant

def read_csv(f):
    if not f: return []
    text = io.TextIOWrapper(f, encoding="utf-8-sig", newline="")
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(text)]

def read_zip(f):
    images = {}
    if f:
        with zipfile.ZipFile(f) as z:
            for n in z.namelist():
                if not n.endswith("/"):
                    images[n.split("/")[-1].lower()] = z.read(n)
    return images

def dec(v):
    try: return Decimal(v.replace(",", "").replace("₦", ""))
    except (InvalidOperation, AttributeError): return None

def boolean(v):
    return v.lower() in ("1", "true", "yes", "y", "tick")

TEXT = ["description","video_url","beauty_section","form","flavor","strength","pack_size","nutrition_information"]
BOOLS = ["is_flash_sale","is_best_seller","is_new","show_in_beauty","is_halal","is_vegan","is_vegetarian","is_sugar_free","is_gluten_free","is_non_gmo"]
IMAGES = [("image","image_filename"),("image2","image2_filename"),("image3","image3_filename"),("image4","image4_filename")]

def run_import(cat_file, prod_file, var_file, zip_file):
    images, report = read_zip(zip_file), []
    cats, prods, vars_ = read_csv(cat_file), read_csv(prod_file), read_csv(var_file)

    for _ in range(5):  # parent > child > grandchild, any order for CSV
        for r in cats:
            if not r.get("name"): continue
            slug = r.get("slug") or slugify(r["name"])
            parent = Category.objects.filter(slug=r.get("parent_slug","")).first() if r.get("parent_slug") else None
            obj, _ = Category.objects.update_or_create(slug=slug, defaults={"name": r["name"], "parent": parent})
            fn = r.get("image_filename","").lower()
            if fn in images: obj.image.save(fn, ContentFile(images[fn]), save=True)
    report.append(f"Categories: {len(cats)}")

    done = 0
    for r in prods:
        if not r.get("name"): continue
        slug = r.get("slug") or slugify(r["name"])
        obj = Product.objects.filter(slug=slug).first() or Product(slug=slug)
        obj.name = r["name"]
        if r.get("category_slug"):
            obj.category = Category.objects.filter(slug=r["category_slug"]).first()
        if r.get("price"): obj.price = dec(r["price"])
        if r.get("old_price"): obj.old_price = dec(r["old_price"])
        if r.get("flash_sale_price"): obj.flash_sale_price = dec(r["flash_sale_price"])
        if r.get("stock"): obj.stock = int(float(r["stock"]))
        for f in TEXT:
            if r.get(f): setattr(obj, f, r[f])
        for f in BOOLS:
            if r.get(f): setattr(obj, f, boolean(r[f]))
        for field, col in IMAGES:
            fn = r.get(col,"").lower()
            if fn in images:
                getattr(obj, field).save(fn, ContentFile(images[fn]), save=False)
        if not obj.image:
            report.append(f"SKIPPED no image: {obj.name}"); continue
        obj.save()  # important: your Flash Sale sync runs here
        if r.get("related_slugs"):
            obj.related_products.set(Product.objects.filter(slug__in=[s.strip() for s in r["related_slugs"].split("|")]))
        done += 1
    report.append(f"Products: {done}/{len(prods)}")

    vdone = 0
    for r in vars_:
        p = Product.objects.filter(slug=r.get("product_slug","")).first()
        if not p: continue
        defaults = {"stock": int(float(r["stock"])) if r.get("stock") else 10}
        if r.get("count"): defaults["count"] = int(float(r["count"]))
        if r.get("price"): defaults["price"] = dec(r["price"])
        if r.get("old_price"): defaults["old_price"] = dec(r["old_price"])
        if r.get("is_default"): defaults["is_default"] = boolean(r["is_default"])
        ProductVariant.objects.update_or_create(
            product=p, form=r.get("form") or None, flavor=r.get("flavor") or None,
            strength=r.get("strength") or None, pack_size=r.get("pack_size") or None,
            defaults=defaults)
        vdone += 1
    report.append(f"Variants: {vdone}/{len(vars_)}")
    return report