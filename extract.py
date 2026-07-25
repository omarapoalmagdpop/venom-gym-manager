import re, json, os
files = ['pages.py', 'owner.py', 'customer_display.py', 'voice.py', 'receipt.py', 'reports.py']
results = set()
for file in files:
    try:
        with open(os.path.join('src', file), 'r', encoding='utf-8') as f:
            content = f.read()
            matches = re.findall(r'[\'"]([^\'"]*[\u0600-\u06FF]+[^\'"]*)[\'"]', content)
            results.update([m.strip() for m in matches if len(m.strip()) > 1])
    except Exception as e:
        print(e)
with open('arabic_terms.json', 'w', encoding='utf-8') as f:
    json.dump(list(results), f, ensure_ascii=False, indent=2)
