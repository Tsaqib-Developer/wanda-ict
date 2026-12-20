import re
with open('Answers_GenerativeAI.yaml', encoding='utf-8') as f:
    content = f.read()

# Find lines with double quotes
for i, line in enumerate(content.split('\n'), 1):
    if '""' in line:
        print(f"Line {i}: {line[:150]}")
