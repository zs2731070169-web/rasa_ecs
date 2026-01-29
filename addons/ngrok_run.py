import time
import argparse
from pyngrok import ngrok

ngrok.set_auth_token("38iAmZklCqzvazACWxirSrQ2Ccj_aLNCiJkCJKrUeBjHRKvN")
parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int)
args = parser.parse_args()
if not args.port:
    parser.error("缺少 --port 参数")
port = args.port

public_url = ngrok.connect(port, "http")
print(public_url)

try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    print("关闭隧道")
    ngrok.kill()
