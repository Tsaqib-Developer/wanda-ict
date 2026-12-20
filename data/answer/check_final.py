with open('Answers_GenerativeAI.yaml', encoding='utf-8') as f:
    content = f.read()

lines = content.split('\n')
for i, line in enumerate(lines, 1):
    if 'human-in-the-loop' in line:
        print(f'Line {i}: {line[:200]}')

intent_count = sum(1 for l in lines if l.strip().startswith('- intent:'))
print(f'Total intents: {intent_count}')
