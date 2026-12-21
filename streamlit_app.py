"""V3.1 questionnaire; same Streamlit entry point, isolated persistent state."""
import re
import streamlit as st
import streamlit.components.v1 as components
from v31_config import ROOT,load_config,display_questions,file_hash
import v31_session as sm

st.set_page_config(page_title='Khảo sát đánh giá quảng cáo video',page_icon='📋',layout='centered',initial_sidebar_state='collapsed')
identity=components.declare_component('survey_v31_identity',path=str(ROOT/'session_component'))
form_ui=components.declare_component('survey_v31_form',path=str(ROOT/'form_v31'))
player=components.declare_component('survey_v31_video',path=str(ROOT/'video_component'))
def log(exc):print('[V31 ERROR]',type(exc).__name__,getattr(exc,'errno',None),flush=True)
try:
    phase=str(st.secrets.get('survey_phase','demo')).strip().lower()
    config_key='v31_cfg_'+phase
    if config_key not in st.session_state:st.session_state[config_key]=load_config(phase)
    revision,current_cfg=st.session_state[config_key]
except Exception as exc:
    log(exc);st.error('Ứng dụng chưa được cấu hình cho giai đoạn này. Vui lòng liên hệ nhóm nghiên cứu.');st.stop()
if phase=='demo':st.info('Bản DEMO — chỉ dùng để kiểm thử.')
ident=identity(scope='videoai-v31-'+phase,key='v31-id-'+phase,default=None)
if ident is None:st.caption('Đang khôi phục phiên khảo sát…');st.stop()
try:token=ident['token'];scope=phase+'_'+sm.token_hash(token)
except Exception:st.error('Vui lòng mở link trực tiếp trong Chrome hoặc Safari và cho phép lưu dữ liệu trang.');st.stop()
snap_key='v31_snap_'+scope;ack_key='v31_ack_'+scope;seen_key='v31_seen_'+scope
if snap_key not in st.session_state:
    try:st.session_state[snap_key]=sm.get_session(phase,token)
    except Exception as exc:log(exc);st.error('Chưa kết nối được dữ liệu khảo sát V3.1. Vui lòng tải lại trang.');st.stop()
p,saved=st.session_state[snap_key];cfg=saved or current_cfg
if st.session_state.get('v31_withdrawn_'+scope):
    st.success('Phiên khảo sát đã được xóa. Cảm ơn bạn.');st.stop()
if st.session_state.get('v31_declined_'+scope):
    st.write('Cảm ơn bạn đã quan tâm. Bạn có thể đóng trang này.');st.stop()
stage=p['stage'] if p else 'consent'
progress={'consent':(1,'Giới thiệu'),'b_age':(2,'Sàng lọc'),'b_rest':(2,'Sàng lọc'),'c':(3,'Quan điểm về quảng cáo'),'video':(4,'Xem video'),'d1':(4,'Xem video'),'ba':(5,'Đánh giá video'),'ads':(5,'Đánh giá video'),'f':(6,'Nội dung video'),'g':(7,'Thông tin cá nhân'),'h':(8,'Quan điểm'),'done':(9,'Hoàn thành')}
if stage in progress:
    n,name=progress[stage];st.progress(n/9,text=f'{n}/9 · {name}')
def event_action(event,stage,action,video=False):
    if not isinstance(event,dict):return
    nonce=event.get('nonce')
    if video:
        if type(nonce)!=int or not 0<=nonce<2**32:return
    elif event.get('stage')!=stage or not isinstance(nonce,str) or not re.fullmatch('[0-9a-f]{32}',nonce):return
    seen=st.session_state.setdefault(seen_key,{})
    if seen.get(stage)==nonce:return
    seen[stage]=nonce
    try:
        state=action(event)
        st.session_state[snap_key]=state
        st.session_state.pop(ack_key,None)
    except sm.SurveyError as exc:
        st.session_state[ack_key]={'stage':stage,'nonce':nonce,'error':str(exc)}
        st.session_state.pop(snap_key,None)
    except Exception as exc:
        log(exc);st.session_state[ack_key]={'stage':stage,'nonce':nonce,'error':'Chưa xác nhận được dữ liệu đã lưu. Vui lòng thử lại.'};st.session_state.pop(snap_key,None)
    st.rerun()
def form(questions,button,action):
    ack=st.session_state.get(ack_key)
    e=form_ui(stage=stage,revision=p['config_revision'] if p else revision,questions=questions,button=button,ack=ack if ack and ack['stage']==stage else None,key='v31-form-'+scope+'-'+stage,default=None)
    event_action(e,stage,action)
if stage=='consent':
    st.title(cfg['title'])
    for x in cfg['introduction']:st.write(x)
    if cfg.get('research_contact'):st.caption('Liên hệ: '+cfg['research_contact'])
    def consent_action(e):
        val=sm.validate_answers([cfg['consent_question']],e.get('data'))['A1']
        if val=='no':st.session_state['v31_declined_'+scope]=True;return (None,None)
        return sm.consent(phase,token,revision,current_cfg)
    form([cfg['consent_question']],'Tiếp tục',consent_action)
elif stage=='screenout':
    st.write(cfg['screenout'])
elif stage=='closed':
    st.write('Cảm ơn bạn. Khảo sát đã đủ số lượng mẫu.')
elif stage=='done':
    st.success(cfg['debriefing'][0])
    for x in cfg['debriefing'][1:]:st.write(x)
    if cfg.get('gift_url'):st.link_button('Tài liệu cảm ơn',cfg['gift_url'])
    if cfg.get('research_contact'):st.caption('Liên hệ: '+cfg['research_contact'])
elif stage=='video':
    st.subheader('Xem video quảng cáo');st.write(cfg['video_instruction'])
    group=p['condition'];source=cfg['video_urls'][group]
    path=ROOT/'video_component'/source
    key='v31_verified_'+path.stem
    if not st.session_state.get(key):
        if not path.is_file() or file_hash(path)!=path.stem:st.error('Video của phiên này không còn khả dụng.');st.stop()
        st.session_state[key]=True
    # Player assets and player live under video_component.
    ack=st.session_state.get(ack_key)
    e=player(source=source,ack=ack if ack and ack['stage']==stage else None,key='v31-video-'+p['id'],default=None)
    event_action(e,stage,lambda e:sm.video_complete(phase,token,e),video=True)
else:
    section=cfg['sections'][stage];st.subheader(section['title'])
    if section.get('instructions'):st.write(section['instructions'])
    if section.get('scale_note'):st.caption(section['scale_note'])
    questions=display_questions(cfg,stage,p['id'])
    form(questions,'Nộp khảo sát' if stage=='h' else 'Tiếp tục',lambda e:sm.advance(phase,token,stage,e.get('data')))
if p:
    with st.expander('Rút khỏi nghiên cứu / xóa dữ liệu phiên'):
        st.write('Thao tác này xóa dữ liệu của phiên hiện tại, không thể hoàn tác.')
        confirm=st.checkbox('Tôi xác nhận muốn xóa dữ liệu phiên này')
        if st.button('Xóa dữ liệu phiên',disabled=not confirm):
            try:sm.withdraw(phase,token);st.session_state[snap_key]=(None,None);st.session_state['v31_withdrawn_'+scope]=True;st.rerun()
            except Exception as exc:log(exc);st.error('Chưa xác nhận được việc xóa. Vui lòng thử lại.')
