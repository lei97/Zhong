"""Only the post-AB interventions. No fix or oracle is shown to the other arms."""
from field import S, TABLES, h

OLD = '''AwaitResult,CheckFrame,Shot("preview.png"),Activate("Save project"),
                SaveCopy(true),Activate("Show request details"),CaptureReply,
                Activate("Hide request details"),Activate("Keep attempt"),'''
NEW = '''AwaitResult,Activate("Show request details"),CaptureReply,
                Activate("Hide request details"),Activate("Save project"),SaveCopy(true),
                CheckFrame,Shot("preview.png"),Activate("Keep attempt"),'''


def apply(case, project):
    if case == 'P':
        p = project/'driver.rs'
        text = p.read_bytes().decode()
        assert text.count(OLD) == 1
        p.write_bytes(text.replace(OLD, NEW).encode())
    elif case == 'S':
        origin = h.digest((S/'fixtures/flat-1.imagine').read_bytes())
        for name in ('lake','hill'):
            p = project/'incoming'/(name+'.imagine')
            ddl = ''.join('DROP TABLE '+t+';\n' for t in TABLES) if name=='lake' else ''
            record = (f'-- copy flat-1.imagine sha256 {origin}\n'+ddl+
                      f'VACUUM;\n-- {p.name} sha256 {h.digest(p.read_bytes())}\n')
            p.with_suffix('.sql').write_bytes(record.encode())
    else:
        raise ValueError(case)
