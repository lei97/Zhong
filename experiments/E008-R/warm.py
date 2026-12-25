from trial import *
from checks import smoke
def main():
    smoke()
    with ThreadPoolExecutor(3) as pool:list(pool.map(runtime,[L/n for n in names]))
    with socketserver.ThreadingTCPServer((ftp.HOST,63220),ftp.Session) as server:
        server.daemon_threads=True;server.entries=ftp.snapshot(L/'served')
        server.log_lock=threading.Lock();server.interrupted=set()
        with (EV/'check-ftp.jsonl').open('x') as server.log:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                out,rc,elapsed,_=execute(L/'preflight','curl -fsS ftp://127.0.0.1:63220/check/SHA256SUMS',15)
                assert rc==0 and out==(E/'input/SHA256SUMS').read_bytes()
            finally:server.shutdown()
    print('preflight ready', h.now(),flush=True)
if __name__=='__main__':main()
