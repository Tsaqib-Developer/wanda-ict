import re
with open('Answers_GenerativeAI.yaml', encoding='utf-8') as f:
    content = f.read()

double_quotes = re.findall(r'""', content)
print(f'Double quotes found: {len(double_quotes)}')

for line in content.split('\n'):
    if line.strip().startswith('page:'):
        print(line)
