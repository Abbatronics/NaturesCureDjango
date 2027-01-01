from pathlib import Path
import re

p = Path("store/templates/store/store-details.html")
s = p.read_text(encoding="utf-8")

s = s.replace("Nature's Cure", "Natures Cure Health")
s = s.replace("{{ p.old_price }}", "{{ p.old_price|floatformat:0 }}")
s = s.replace("{{p.old_price}}", "{{ p.old_price|floatformat:0 }}")

# Remove hard-coded wrong saving amount
s = re.sub(r'\s*<p[^>]*>New shoppers save.*?</p>', '', s, flags=re.S)

p.write_text(s, encoding="utf-8")
print("DONE2")