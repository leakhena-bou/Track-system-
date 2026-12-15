p = r'd:\Track-system\Track-system--main\static\modal.js'
with open(p, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Fix line 193 (0-indexed 192): change preload to auto and fix error message
for i in range(len(lines)):
    if 'controls: true' in lines[i] and 'el("video"' in lines[i-1] if i > 0 else False:
        lines[i] = lines[i].replace('preload: "metadata"', 'preload: "auto"')
    if 'onerror = () => showNote' in lines[i] and 'expired' in lines[i]:
        lines[i] = '    node.onerror = () => showNote("Video link expired. Re-run tracking or click Open on Facebook.");\n'

content = ''.join(lines)

# Fix garbled characters in the checkSound block
content = content.replace('â€”', '—')
content = content.replace('â€œ', '"')
content = content.replace('â€', '"')

with open(p, 'w', encoding='utf-8') as f:
    f.write(content)

print("Fixed!")