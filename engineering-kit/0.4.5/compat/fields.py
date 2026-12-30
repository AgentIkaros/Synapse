def access_sets(text):
    """Lint annotated legacy text. This function never tries to resolve a real project file."""
    import runpy
    canonical=runpy.run_path(str(Path(__file__).with_name('order_scope.py')))['canonical']
    labels={'可读输入':set(),'冻结输入':set(),'写入集':set(),'可写产物':set()}
    for m in re.finditer(r'(?m)^[ \t]*(?:[-*][ \t]+)?(可读输入|冻结输入|写入集|可写产物)[ \t]*[：:][ \t]*([^\r\n]*)',text):
        for item in re.split(r'[、，,；; \t]+',m[2]):
            if item and item.lower() not in NONE_WORDS:
                labels[m[1]].add(canonical(item.strip(chr(96))))
    reads=labels['可读输入']
    frozen=labels['冻结输入']
    if not frozen<=reads:raise ValueError('frozen missing')
    outputs=labels['写入集']|labels['可写产物']
    if labels['写入集'] and labels['可写产物'] and labels['写入集']!=labels['可写产物']:raise ValueError('output mismatch')
    if any(overlaps(a,b) for a in reads for b in outputs):raise ValueError('input write')
    return sorted(reads),sorted(outputs)
