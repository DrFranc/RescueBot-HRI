"""Loopback-only command centre. A fresh cookie is issued to this Edge window."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit

import win32api
import win32event
import winerror

from control import HOME,HERE,Control,thread

EDGE=Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
STATIC={"index.html":"text/html","app.js":"text/javascript","map.js":"text/javascript","style.css":"text/css",
        "site.svg":"image/svg+xml","uav.png":"image/png","g1.png":"image/png","g2.png":"image/png"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def setup(self):
        super().setup()
        self.connection.settimeout(6)

    @property
    def ctrl(self):
        return self.server.ctrl

    def handle(self):
        try:super().handle()
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError,TimeoutError):pass

    def headers_for(self,mime):
        self.send_header('Content-Type',mime)
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'")

    def reply(self,data,mime="application/json; charset=utf-8",code=200):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode("utf8")
        self.send_response(code)
        self.headers_for(mime)
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        origin=self.headers.get("Origin")
        cookie=self.headers.get("Cookie","").split("; ")
        return (self.headers.get("Host")==self.server.host and
                origin in (None,"http://"+self.server.host) and self.server.cookie in cookie)

    def stream(self,key):
        self.send_response(200)
        self.headers_for("multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        last=None
        while not self.ctrl.done.is_set():
            frame=self.ctrl.frames.get(key)
            if frame and frame is not last:
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "+
                                 str(len(frame)).encode()+b"\r\n\r\n"+frame+b"\r\n")
                last=frame
            time.sleep(.048)

    def positions(self):
        # Read-only telemetry. This stream deliberately does not refresh the control heartbeat.
        self.send_response(200)
        self.headers_for("text/event-stream; charset=utf-8")
        self.send_header("Connection","close")
        self.end_headers()
        self.close_connection=True
        self.wfile.write(b"retry: 2000\n\n")
        last=-1.
        while not self.ctrl.done.is_set():
            pkt=self.ctrl.pose_update
            if pkt and pkt[0]>last and time.monotonic()-pkt[0]<.5:
                last,devices=pkt
                message=json.dumps(devices,allow_nan=False,separators=(",",":"))
                self.wfile.write(b"data: "+message.encode()+b"\n\n")
                self.wfile.flush()
            self.ctrl.done.wait(.02)

    def do_GET(self):
        if self.path==self.server.ticket and self.headers.get("Host")==self.server.host:
            self.server.ticket=None
            self.send_response(303)
            self.send_header("Set-Cookie",self.server.cookie+"; HttpOnly; SameSite=Strict; Path=/")
            self.send_header("Location","/")
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            return
        if not self.allowed():
            return self.reply({},code=403)
        path=urlsplit(self.path).path
        file=path[1:] or "index.html"
        if file in STATIC:
            path=HERE/"web"/file
            if not path.is_file():return self.reply({},code=404)
            mime=STATIC[file]
            return self.reply(path.read_bytes(),mime+("; charset=utf-8" if mime.startswith("text/") else ""))
        if path.startswith("/evidence/"):
            from control import EVIDENCE
            name=path[len("/evidence/"):]
            if EVIDENCE.fullmatch(name):
                image=self.ctrl.evidence_dir/name
                if image.is_file():return self.reply(image.read_bytes(),"image/jpeg")
            return self.reply({},code=404)
        if path=="/api/stream":
            return self.positions()
        if path=="/api/state":
            c=self.ctrl
            c.last_ping=time.monotonic()
            c.left=0.
            c.write("sim",dict(action="heartbeat"))
            return self.reply(c.snapshot())
        if path=="/api/report" and self.ctrl.report:
            return self.reply(Path(self.ctrl.report).read_bytes(),"text/html; charset=utf-8")
        if path in ("/cam/uav","/cam/g1","/cam/g2","/cam/hand"):
            return self.stream(path.split("/")[-1])
        self.reply({},code=404)

    def do_POST(self):
        if not self.allowed() or self.path!="/api/cmd" or self.headers.get_content_type()!="application/json":
            return self.reply({},code=403)
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<4096:raise ValueError("请求大小无效")
            d=json.loads(self.rfile.read(n))
            ok,msg=self.ctrl.post(d)
            answer=dict(ok=ok,message=msg)
            if ok and d.get("action")=="estop":
                locked=self.ctrl.snapshot()
                if locked.get("estop"):answer["locked"]=locked
            self.reply(answer)
        except (ValueError,TypeError,KeyError) as exc:
            self.reply(dict(ok=False,message="参数不正确 "+str(exc)[:80]),code=400)


class Desk(ThreadingHTTPServer):
    daemon_threads=True
    request_queue_size=40
    def __init__(self,c):
        super().__init__(('127.0.0.1',0),Handler)
        self.host="127.0.0.1:"+str(self.server_port)
        self.ctrl=c
        self.ticket="/enter/"+secrets.token_urlsafe(24)
        self.cookie="fleet"+str(self.server_port)+"="+secrets.token_hex(24)
        self.url="http://"+self.host+self.ticket


def main(test=False,open_panel=None):
    guard=win32event.CreateMutex(None,False,r"Local\RescueBot-HRI-M4-Live")
    if win32api.GetLastError()==winerror.ERROR_ALREADY_EXISTS:
        raise RuntimeError("救援系统或旧语音程序正在运行，请先退出上一套。")
    try:
        folder=HOME/"启动日志"/("联合搜救-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        folder.mkdir(parents=True)
        print("本轮记录",folder,flush=True)
        c=Control(folder,silent=test)
        with Desk(c) as srv:
            thread(srv.serve_forever)
            try:
                c.start()
                if open_panel is not None:
                    thread(open_panel,c,srv.url)
                elif not test:
                    if not EDGE.is_file():
                        os.startfile(srv.url)
                    else:
                        subprocess.Popen([str(EDGE),"--app="+srv.url,"--start-maximized","--no-first-run"],
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)
                    print("保留此窗口 · 点击大屏的联合搜救开始任务，关闭大屏结束。",flush=True)
                c.monitor()
            except KeyboardInterrupt:
                pass
            finally:
                c.stop()
                srv.shutdown()
            if c.error:raise RuntimeError(c.error)
            print("仿真已关闭。",c.report,flush=True)
    finally:
        guard.Close()


if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("启动未完成。",exc,flush=True)
        raise SystemExit(1)
