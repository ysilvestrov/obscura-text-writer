def metrics(node, m=None):
    m = m if m is not None else {'objects': 0, 'props': 0, 'arrays': 0, 'free_strings': 0, 'enums': 0, 'enum_values': 0}
    if isinstance(node, dict):
        t = node.get('type')
        if t == 'object':
            m['objects'] += 1; m['props'] += len(node.get('properties', {}))
        elif t == 'array':
            m['arrays'] += 1
        elif t == 'string' and 'enum' not in node:
            m['free_strings'] += 1
        if 'enum' in node:
            m['enums'] += 1; m['enum_values'] += len(node['enum'])
        for k, v in node.items():
            if k == 'properties':
                for vv in v.values(): metrics(vv, m)
            elif isinstance(v, (dict, list)) and k != 'enum':
                metrics(v, m)
    elif isinstance(node, list):
        for v in node: metrics(v, m)
    return m
