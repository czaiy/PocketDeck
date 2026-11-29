# -*- coding: utf-8 -*-
"""真机测试辅助: 查询本机 /mic_status (自签证书直过)"""
import json
import ssl
import sys
import urllib.request

TOKEN = open(r"D:\AI-agent\KZQ\pc-remote\token.txt", encoding="utf-8").read().strip()
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
url = f"https://127.0.0.1:9722/mic_status?t={TOKEN}"
r = urllib.request.urlopen(url, timeout=5, context=ctx)
print(json.dumps(json.loads(r.read().decode()), ensure_ascii=False))
