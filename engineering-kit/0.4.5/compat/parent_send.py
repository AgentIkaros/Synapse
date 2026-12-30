def parent_send(box, a):
    """New project inbox is a local report to the project coordinator, never an approval API."""
    if a.to and a.to.strip()!='coordinator':
        raise Fail('只允许本项目直属总控信箱。其他层级请沿原派单通道交直属上级。')
    if a.status=='NEED_DECISION':
        a.status='BLOCKED'
    a.to='coordinator'
    return cmd_send(box,a)

def local_pending_only(box,a):
    raise Fail('本收件箱只收工作回执。真正的审批由指定对人总控走原授权渠道，不可用本地身份代办。')

def repeated_parent_notice(box,item):
    # Compare only the current local queue. A shared inbox is never scanned for this purpose.
    if box.external or item['status']!='BLOCKED':return False
    for old in reversed(all_messages(box)):
        if key_of(old)!=key_of(item) or old.get('from')!=item.get('from') or old.get('to')!=item.get('to'):continue
        return all(old.get(k)==item.get(k) for k in ('status','summary','recommend','file','task'))
    return False
