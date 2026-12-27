"""V4.0 HTML application. No Streamlit, no database credentials in the browser."""
import logging,re,secrets
from urllib.parse import urlparse
from fastapi import FastAPI,Request,Response,HTTPException,Depends
from fastapi.responses import FileResponse,JSONResponse,RedirectResponse
from fastapi.security import HTTPBasic,HTTPBasicCredentials
from fastapi.encoders import jsonable_encoder
from settings import ROOT,load_settings,PHASES,on_vercel
from instrument import load_config,display_questions
from storage import Database
from study import Study,SurveyError
import exports
log=logging.getLogger('survey')
PROGRESS={'consent':(1,'Giới thiệu'),'b_age':(2,'Sàng lọc'),'b_rest':(2,'Sàng lọc'),'c':(3,'Quan điểm về quảng cáo'),'video':(4,'Xem video'),'d1':(4,'Xem video'),'ba':(5,'Đánh giá thương hiệu'),'ads':(5,'Đánh giá video'),'f':(6,'Nội dung video'),'g':(7,'Thông tin cá nhân'),'h':(8,'Quan điểm'),'done':(9,'Hoàn thành')}
def create_app(settings=None):
    s=settings or load_settings();rev,cfg=load_config(s.phase);db=Database(s);study=Study(db,rev,cfg)
    app=FastAPI(title='Survey HTML V4.0',docs_url=None,redoc_url=None,openapi_url=None)
    app.state.study=study;app.state.settings=s
    cookie='survey_v40_'+s.phase
    auth=HTTPBasic(auto_error=False)
    @app.middleware('http')
    async def headers(req,call_next):
        length=req.headers.get('content-length','')
        if req.method=='POST' and (length.isdigit() and int(length)>65536):
            return JSONResponse({'detail':'Dữ liệu quá lớn.'},status_code=413)
        res=await call_next(req)
        res.headers['X-Content-Type-Options']='nosniff'
        res.headers['Referrer-Policy']='no-referrer'
        res.headers['X-Frame-Options']='DENY'
        res.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        if req.url.path.startswith('/api') or req.url.path in ('/','/admin'):res.headers['Cache-Control']='private, no-store'
        return res
    @app.exception_handler(SurveyError)
    def domain_error(req,exc):return JSONResponse({'detail':str(exc)},status_code=409)
    @app.exception_handler(Exception)
    def generic_error(req,exc):
        log.error('Survey failure: %s',type(exc).__name__)
        return JSONResponse({'detail':'Chưa xác nhận được dữ liệu. Vui lòng thử lại; không cần làm lại từ đầu.'},status_code=503,headers={'Cache-Control':'no-store'})
    def existing_token(req):
        token=req.cookies.get(cookie,'')
        if not re.fullmatch('[0-9a-f]{64}',token):raise HTTPException(409,'Phiên khảo sát chưa sẵn sàng. Vui lòng tải lại trang.')
        return token
    def set_token(res,token):
        res.set_cookie(cookie,token,max_age=30*24*3600,httponly=True,secure=s.secure_cookie,samesite='lax',path='/')
    def require_mutation(req):
        # A cross-site form cannot set this header; no CORS is enabled.
        if req.headers.get('x-survey-request')!='1':raise HTTPException(403,'Yêu cầu không hợp lệ.')
        origin=req.headers.get('origin')
        if origin and (urlparse(origin).netloc.lower()!=req.headers.get('host','').lower()):raise HTTPException(403,'Yêu cầu không hợp lệ.')
    def require_admin(credentials:HTTPBasicCredentials|None=Depends(auth)):
        if not s.admin_password:raise HTTPException(503,'Chưa thiết lập ADMIN_PASSWORD.')
        if not credentials or credentials.username!='admin' or not secrets.compare_digest(credentials.password.encode(),s.admin_password.encode()):
            raise HTTPException(401,'Không được phép.',headers={'WWW-Authenticate':'Basic realm="Survey Admin", charset="UTF-8"'})
        return True
    def public_state(p,c,declined=False,withdrawn=False):
        stage='withdrawn' if withdrawn else 'declined' if declined else p['stage'] if p else 'consent'
        result={'stage':stage,'phase':s.phase,'progress':PROGRESS.get(stage),'can_withdraw':bool(p)}
        if stage=='consent':result.update(title=c['title'],introduction=c['introduction'],research_contact=c.get('research_contact'),questions=[c['consent_question']])
        elif stage=='video':result.update(title='Xem video quảng cáo',instructions=c['video_instruction'],video_url='/api/video',video_duration=c['video_duration'])
        elif stage=='done':result.update(debriefing=c['debriefing'],gift_url=c.get('gift_url'),research_contact=c.get('research_contact'))
        elif stage=='screenout':result['message']=c['screenout']
        elif stage=='closed':result['message']='Cảm ơn bạn. Khảo sát đã đủ số lượng mẫu.'
        elif stage=='declined':result['message']='Cảm ơn bạn đã quan tâm. Bạn có thể đóng trang này.'
        elif stage=='withdrawn':result['message']='Dữ liệu phiên khảo sát đã được xóa. Cảm ơn bạn.'
        else:result.update(**c['sections'][stage],questions=display_questions(c,stage,p['id']))
        return result
    @app.get('/')
    def index():return FileResponse(ROOT/'web/index.html')
    @app.get('/api/state')
    def state(req:Request,res:Response):
        token=req.cookies.get(cookie,'')
        if not re.fullmatch('[0-9a-f]{64}',token):
            token=secrets.token_hex(32);set_token(res,token)
            return public_state(None,cfg)
        p,c=study.get(s.phase,token);return public_state(p,c)
    @app.post('/api/step')
    def step(req:Request,body:dict):
        require_mutation(req);token=existing_token(req);stage=body.get('stage')
        if stage=='consent':
            p,c=study.consent(s.phase,token,body.get('data'))
            return public_state(p,c,declined=p is None)
        if stage=='video':p,c=study.video_complete(s.phase,token,body.get('data') or {})
        else:p,c=study.advance(s.phase,token,stage,body.get('data'))
        return public_state(p,c)
    @app.get('/api/video')
    def video(req:Request):
        p,c=study.get(s.phase,existing_token(req))
        if not p or p['stage']!='video' or not p['cell']:raise HTTPException(404,'Video không khả dụng ở bước này.')
        product,group=p['cell'].rsplit('_',1);name=c['stimuli'][product]['files'][group]
        if not re.fullmatch('[0-9a-f]{64}\\.mp4',name):raise HTTPException(404)
        path=ROOT/'assets'/name
        if not path.is_file():raise HTTPException(404,'Video không khả dụng. Liên hệ nhóm nghiên cứu.')
        # Current config is verified at startup. Old frozen versions are content verified once at first retrieval.
        if p['config_revision']!=rev:
            from instrument import file_hash
            if file_hash(path)!=path.stem:raise HTTPException(503,'Video của phiên không còn đúng phiên bản.')
        if on_vercel():
            # Only the assigned clip is returned. CDN routes contain no brand/condition identifiers.
            # The hash-named file is a public asset; never put participant data in public/.
            return RedirectResponse('/media/'+name,status_code=307,headers={'Cache-Control':'private, no-store'})
        return FileResponse(path,media_type='video/mp4',headers={'Cache-Control':'private, no-store','Accept-Ranges':'bytes'})
    @app.post('/api/withdraw')
    def withdraw(req:Request,res:Response,body:dict):
        require_mutation(req)
        if body.get('confirm') is not True:raise HTTPException(400,'Cần xác nhận.')
        study.withdraw(s.phase,existing_token(req));res.delete_cookie(cookie,path='/')
        return public_state(None,cfg,withdrawn=True)
    @app.get('/admin')
    def admin(_=Depends(require_admin)):return FileResponse(ROOT/'web/admin.html')
    @app.get('/api/admin/{phase}')
    def dashboard(phase:str,_=Depends(require_admin)):
        if phase not in PHASES:raise HTTPException(404)
        q,counts,headers,rows,configs=exports.snapshot(study,phase)
        return jsonable_encoder({'phase':phase,'target_per_cell':q['target_per_cell'],'counts':counts,'headers':headers,'rows':rows,'revision':rev,'frozen_revision':q['frozen_revision'],'storage':s.mode,'active_phase':s.phase,'brands':{k:v['brand'] for k,v in cfg['stimuli'].items()}})
    @app.get('/api/admin/{phase}/export/{kind}')
    def export(phase:str,kind:str,_=Depends(require_admin)):
        if phase not in PHASES or kind not in ('csv','xlsx'):raise HTTPException(404)
        q,counts,headers,rows,configs=exports.snapshot(study,phase)
        if kind=='csv':data=exports.csv_text(headers,rows).encode('utf-8');media='text/csv; charset=utf-8'
        else:data=exports.workbook_bytes(headers,rows,configs,phase,counts,q['target_per_cell']);media='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        return Response(data,media_type=media,headers={'Content-Disposition':f'attachment; filename="responses_v40_{phase}.{kind}"'})
    @app.get('/health')
    def health():return {'status':'ok','version':'4.0'}
    # Only public CSS/JS, not the assets or configuration or admin HTML.
    @app.get('/web/{name}')
    def web(name:str):
        if name not in ('survey.js','admin.js','style.css'):raise HTTPException(404)
        return FileResponse(ROOT/'web'/name)
    return app
app=create_app()
