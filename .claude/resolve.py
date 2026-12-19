import re, sys
for p in sys.argv[1:]:
    s = open(p, encoding='utf-8', newline='').read()
    def fix(m):
        a, b = m.group(1), m.group(2)
        if '"mpatrol"' in a and a.rstrip().endswith('}') and b.rstrip().endswith('}'):
            ka = set(re.findall(r'"(\w+)": "', a))
            extra = [x for x in re.findall(r'"(\w+)": "([A-Z0-9]+\.PRG)"', b) if x[0] not in ka]
            line = a.rstrip()
            nl = a[len(line):]
            return line[:-1] + ''.join(', "%s": "%s"' % x for x in extra) + '}' + nl
        return a + b
    s2 = re.sub(r'<<<<<<< [^\n]*\n(.*?)=======\r?\n(.*?)>>>>>>> [^\n]*\n', fix, s, flags=re.S)
    open(p, 'w', encoding='utf-8', newline='').write(s2)
