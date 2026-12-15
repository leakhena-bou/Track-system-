p = r'd:\Track-system\Track-system--main\static\modal.js'
with open(p, 'r', encoding='utf-8') as f:
    content = f.read()

# Replace the garbled error message
content = content.replace(
    'node.onerror = () => showNote("This video can\'t be played here (the link may have expired). Use â€œOpen on \" + p.label + \"â€ to watch it.");',
    'node.onerror = () => showNote("Video link expired. Re-run tracking to get fresh links, or click Open on Facebook.");'
)

# Replace the garbled comments
content = content.replace(
    '          // Preload but do NOT play from setTimeout â€” that is not a user gesture,\n          // so browsers block audio.play(). Attachment happens via the "play"\n          // event listener below (which IS a user gesture).',
    '          // Preload but do NOT play from setTimeout — that is not a user gesture,\n          // so browsers block audio.play(). Attachment happens via the "play"\n          // event listener below (which IS a user gesture).'
)

content = content.replace(
    '      } else { showNote("This video is video-only â€” \" + p.label + \" keeps the soundtrack separate, and no audio track was included. Use â€œOpen on \" + p.label + \"â€ to hear it."); }',
    '      } else { showNote("This video has no sound track. Use Open on Facebook to hear it."); }'
)

# Change preload from "metadata" to "auto" so video starts loading faster
content = content.replace('preload: "metadata"', 'preload: "auto"')

with open(p, 'w', encoding='utf-8') as f:
    f.write(content)

print("Done!")