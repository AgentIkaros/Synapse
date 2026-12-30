"""Common optional scope constraints for the local demonstrations. No grant issuance."""
def within_binding(permit, key):
    for k in ("task","round","version"):
        if k in permit and (type(permit[k]) is not type(key[k]) or permit[k]!=key[k]):
            return False
    if "versions" in permit:
        allowed=permit["versions"]
        if (type(allowed) is not list or any(type(v) is not str or not v.strip() for v in allowed)
                or key["version"] not in allowed):
            return False
    return True
