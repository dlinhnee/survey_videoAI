import argparse,os,secrets
import uvicorn
from settings import load_settings
p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8506);p.add_argument('--host',default='127.0.0.1');a=p.parse_args()
s=load_settings()
if not s.admin_password:
    os.environ['ADMIN_PASSWORD']=secrets.token_urlsafe(20)
    print('Local demo admin only — username: admin; password: '+os.environ['ADMIN_PASSWORD'],flush=True)
print(f'Khảo sát: http://localhost:{a.port}/ | Dashboard: http://localhost:{a.port}/admin',flush=True)
if s.secure_cookie:print('WARNING: secure cookies are enabled. Use HTTPS in deployment; set secure_cookie=false for local HTTP.',flush=True)
uvicorn.run('server:app',host=a.host,port=a.port)
