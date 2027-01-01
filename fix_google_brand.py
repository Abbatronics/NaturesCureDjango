from pathlib import Path
import re

root = Path(__file__).parent
base = next(root.rglob("templates/base.html"))
detail = next(root.rglob("store-details.html"))

# ---------- base.html ----------
s = base.read_text(encoding="utf-8")

# Remove second conflicting title
s = re.sub(r"\s*<title>\{% block title %\}.*?\{% endblock %\}</title>", "", s)

s = s.replace(
    "Nature's Cure - Supplements, Beauty & Wholesale in Nigeria",
    "Natures Cure Health - Supplements, Beauty & Wholesale in Nigeria",
)
s = s.replace(
    "Nature's Cure - Supplements & Wholesale",
    "Natures Cure Health - Supplements & Wholesale",
)
s = s.replace(
    '{% block twitter_title %}Nature\'s Cure{% endblock %}',
    "{% block twitter_title %}Natures Cure Health{% endblock %}",
)

# Fix broken og:image
s = s.replace(
    "{{ request.build_absolute_uri }}{% static 'logo.png' %}",
    "https://naturescurehealth.com{% static 'Natures-cure-logo.jpg' %}",
)

brand_code = """
  <meta property="og:site_name" content="Natures Cure Health">
  <meta name="application-name" content="Natures Cure Health">
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Organization",
        "@id": "https://naturescurehealth.com/#organization",
        "name": "Natures Cure Health",
        "alternateName": "Natures Cure Pharmaceutical",
        "url": "https://naturescurehealth.com/",
        "logo": "https://naturescurehealth.com{% static 'Natures-cure-logo.jpg' %}"
      },
      {
        "@type": "WebSite",
        "@id": "https://naturescurehealth.com/#website",
        "name": "Natures Cure Health",
        "alternateName": "naturescurehealth.com",
        "url": "https://naturescurehealth.com/",
        "publisher": {"@id": "https://naturescurehealth.com/#organization"}
      }
    ]
  }
  </script>
"""

if "og:site_name" not in s:
    s = s.replace("</head>", brand_code + "</head>", 1)

base.write_text(s, encoding="utf-8")
print("base.html fixed:", base)

# ---------- store-details.html ----------
d = detail.read_text(encoding="utf-8")

# Format price in title/description, no .00 confusion
d = d.replace("{{ p.price }}", "{{ p.price|floatformat:0 }}")
d = d.replace("{{p.price}}", "{{ p.price|floatformat:0 }}")

product_code = """
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Product",
  "name": "{{ p.name|escapejs }}",
  "description": "{{ p.description|striptags|truncatechars:300|escapejs }}",
  "sku": "{{ p.id }}",
  {% if p.image %}"image": ["https://naturescurehealth.com{{ p.image.url }}"],{% endif %}
  "brand": {"@type": "Brand", "name": "{{ p.brand|escapejs }}"},
  "offers": {
    "@type": "Offer",
    "url": "{{ request.build_absolute_uri }}",
    "priceCurrency": "NGN",
    "price": "{{ p.price|floatformat:2 }}",
    "availability": "{% if p.stock > 0 %}https://schema.org/InStock{% else %}https://schema.org/OutOfStock{% endif %}",
    "itemCondition": "https://schema.org/NewCondition"
  }
}
</script>
"""

if '"@type": "Product"' not in d:
    if "{% block extra_css %}" in d:
        d = d.replace("{% block extra_css %}", "{% block extra_css %}" + product_code, 1)
    else:
        d += "\n{% block extra_css %}" + product_code + "{% endblock %}\n"

detail.write_text(d, encoding="utf-8")
print("store-details.html fixed:", detail)
print("DONE")