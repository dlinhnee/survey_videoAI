"""Public survey entry point. Deploy this file, not admin_app.py."""
import streamlit as st
import streamlit.components.v1 as components
from pathlib import Path
from datetime import datetime, timezone
from config import ROOT, load_config, PRE_QUESTIONS, DEMO_QUESTIONS, file_hash
import session_manager as sm

st.set_page_config(page_title='Khảo sát trải nghiệm quảng cáo',page_icon='📋',layout='centered',initial_sidebar_state='collapsed')
identity=components.declare_component('survey_browser_identity',path=str(ROOT/'session_component'))
player=components.declare_component('survey_video_player',path=str(ROOT/'video_component'))

def pick(q):
    opts={o['value']:o['label'] for o in q['options']}
    return st.selectbox(q['text'],list(opts),index=None,format_func=opts.get,placeholder='Chọn câu trả lời',key='profile_'+q['id'])

def act(fn,*args):
    try:fn(*args)
    except sm.SurveyError as exc:st.warning(str(exc));return False
    except Exception:st.error('Không thể lưu dữ liệu. Vui lòng thử lại; nếu lỗi tiếp diễn, liên hệ nhóm nghiên cứu.');return False
    return True

try:
    phase=str(st.secrets.get('survey_phase','demo')).strip().lower()
    revision,current_cfg=load_config(phase)
except Exception:
    st.error('Ứng dụng chưa được cấu hình đúng. Vui lòng liên hệ nhóm nghiên cứu.');st.stop()

st.caption('NGHIÊN CỨU TRẢI NGHIỆM QUẢNG CÁO')
if phase=='demo':st.info('Bản DEMO — dữ liệu chỉ dùng kiểm thử. Không nhập tên thật.')
identity_value=identity(scope='videoai-v3-'+phase,key='browser-'+phase,default=None)
if identity_value is None:
    st.caption('Đang khôi phục phiên khảo sát…');st.stop()
if not isinstance(identity_value,dict) or identity_value.get('error') or not identity_value.get('token'):
    st.error('Trình duyệt không cho lưu phiên. Vui lòng mở link trực tiếp trong Chrome/Safari và cho phép lưu dữ liệu trang.');st.stop()
token=identity_value['token']
try:p,saved=sm.get_session(phase,token)
except Exception as exc:
    import traceback
    print("[V3 DB ERROR]", type(exc).__name__,
          "errno=", getattr(exc, "errno", None),
          "sqlstate=", getattr(exc, "sqlstate", None), flush=True)
    for frame in traceback.extract_tb(exc.__traceback__):
        print(Path(frame.filename).name, frame.lineno, frame.name, flush=True)
    st.error('Không kết nối được dữ liệu khảo sát. Vui lòng tải lại trang.')
    st.stop()
cfg=saved or current_cfg
st.title(cfg['title'])
if st.session_state.get('withdrawn_'+phase):
    st.success('Phiên khảo sát đã được xóa. Cảm ơn bạn.');st.stop()
if not p:
    st.progress(20,text='1/5 · Đồng ý tham gia')
    st.write(cfg['introduction']);st.write(cfg['consent_text']);st.caption(cfg['privacy_notice'])
    if cfg.get('research_contact'):st.write('Liên hệ nghiên cứu: '+cfg['research_contact'])
    choice_key = 'consent_choice_'+phase
    error_key = 'consent_error_'+phase

    def submit_consent():
        choice = st.session_state.get(choice_key)
        if choice != 'Tôi đồng ý':
            st.session_state[error_key] = (
                'Cảm ơn bạn đã quan tâm. Bạn có thể đóng trang này.'
                if choice == 'Tôi không đồng ý'
                else 'Vui lòng chọn câu trả lời.'
            )
            return

        try:
            sm.consent(phase, token, revision, current_cfg)
            st.session_state.pop(error_key, None)
        except sm.SurveyError as exc:
            st.session_state[error_key] = str(exc)
        except Exception:
            st.session_state[error_key] = 'Không thể lưu dữ liệu. Vui lòng thử lại.'

    with st.form('consent_'+phase, border=False):
        st.radio(
            'Bạn có đồng ý tham gia khảo sát không?',
            ['Tôi đồng ý','Tôi không đồng ý'],
            index=None,
            key=choice_key
        )
        st.form_submit_button(
            'Tiếp tục',
            type='primary',
            use_container_width=True,
            on_click=submit_consent
        )

    if st.session_state.get(error_key):
        st.warning(st.session_state.pop(error_key))
else:
    # Offer withdrawal on every recorded stage, including after submission.
    if not p['condition']:
        st.progress(40,text='2/5 · Thông tin cá nhân');st.subheader('Thông tin cá nhân')
        st.caption('Bạn có thể dùng biệt danh hoặc bỏ qua tên/năm sinh. Các câu còn lại có lựa chọn không muốn trả lời.')
        with st.form('personal'):
            profile={'respondent_name':st.text_input('Tên hoặc biệt danh (không bắt buộc)',max_chars=100),
                     'birth_year':st.number_input('Năm sinh (không bắt buộc)',min_value=1900,max_value=datetime.now(timezone.utc).year,step=1,value=None,placeholder='Ví dụ: 2005')}
            profile.update({q['id']:pick(q) for q in PRE_QUESTIONS})
            go=st.form_submit_button('Tiếp tục xem video',type='primary',use_container_width=True)
        if go and act(sm.assign,phase,token,profile):st.rerun()
    elif p['submitted_at']:
        st.progress(100,text='5/5 · Hoàn thành');st.success('Cảm ơn bạn! Câu trả lời đã được lưu thành công.')
        st.write(cfg['debriefing'])
        if cfg.get('research_contact'):st.write('Liên hệ: '+cfg['research_contact'])
    elif not p['video_at']:
        st.progress(60,text='3/5 · Xem video');st.subheader('Xem video quảng cáo')
        st.write('Vui lòng bật âm thanh nếu có và xem hết video trước khi tiếp tục.')
        path=ROOT/'video_component'/cfg['video_url']
        if not path.is_file() or file_hash(path)!=cfg['video_sha256']:
            st.error('Video của phiên này không còn khả dụng. Liên hệ nhóm nghiên cứu.');st.stop()
        event=player(source=cfg['video_url'],label=cfg['ai_label'] if p['condition']=='A' else '',key='video-'+p['id'],default=None)
        if isinstance(event,dict) and event.get('nonce')!=st.session_state.get('last_video_'+p['id']):
            st.session_state['last_video_'+p['id']]=event.get('nonce')
            if act(sm.video_complete,phase,token,event):st.rerun()
    else:
        st.progress(80,text='4/5 · Đánh giá quảng cáo');st.subheader('Cảm nhận của bạn')
        st.caption('1 — Hoàn toàn không đồng ý · 7 — Hoàn toàn đồng ý')
        with st.form('outcomes'):
            answers={q['id']:st.radio(q['text'],list(range(1,8)),index=None,horizontal=True,key='q_'+p['id']+'_'+q['id']) for q in cfg['questions']}
            check=st.radio('Bạn có nhìn thấy thông báo rằng quảng cáo được thực hiện bởi AI không?', ['yes','no','unsure'],index=None,format_func={'yes':'Có','no':'Không','unsure':'Không chắc'}.get)
            # Ask after exposure and outcomes to avoid pre-exposure AI priming.
            familiarity=pick(next(q for q in DEMO_QUESTIONS if q['id']=='ai_familiarity'))
            send=st.form_submit_button('Nộp khảo sát',type='primary',use_container_width=True)
        if send and act(sm.submit,phase,token,answers,check,familiarity):st.rerun()
    if p['condition'] and not p['submitted_at']:
        expired=not p['reservation_expires_at'] or p['reservation_expires_at']<=sm.now()
        if expired:
            st.caption('Phiên đã hết thời gian giữ suất. Bạn vẫn có thể hoàn thành; nhóm đã phân không thay đổi.')
            if st.button('Khôi phục suất nếu còn trống') and act(sm.resume,phase,token):st.rerun()
    with st.expander('Rút khỏi nghiên cứu / xóa dữ liệu phiên'):
        st.write('Thao tác này xóa câu trả lời và thông tin cá nhân của phiên hiện tại. Không thể hoàn tác.')
        confirm=st.checkbox('Tôi xác nhận muốn xóa dữ liệu phiên này')
        if st.button('Xóa dữ liệu phiên',disabled=not confirm):
            if act(sm.withdraw,phase,token):
                st.session_state['withdrawn_'+phase]=True;st.rerun()
