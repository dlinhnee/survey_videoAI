"""Private admin entry point. Enable Community Cloud private app access."""
import secrets, time
import streamlit as st
from config import PHASES
from export_data import snapshot,csv_text,QUALITY_LABELS
from survey_excel_runtime import workbook_bytes

st.set_page_config(page_title='Research Admin V3',page_icon='📊',layout='wide')
st.title('Research Admin · V3.0')
st.caption('AI Disclosure · Advertising Skepticism · Brand Attitude')
# Platform-private access is the primary boundary; this is a second password gate.
try: expected=str(st.secrets['admin_password'])
except Exception:st.error('Chưa cấu hình quyền quản trị.');st.stop()
if len(expected)<16:st.error('Chưa cấu hình mật khẩu quản trị đủ mạnh.');st.stop()
if not st.session_state.get('admin_ok'):
    if time.monotonic()<st.session_state.get('retry_after',0):st.warning('Vui lòng thử lại sau ít giây.');st.stop()
    with st.form('login'):
        password=st.text_input('Mật khẩu quản trị',type='password');ok=st.form_submit_button('Đăng nhập')
    if ok:
        if secrets.compare_digest(password.encode(),expected.encode()):st.session_state['admin_ok']=True;st.rerun()
        else:st.session_state['retry_after']=time.monotonic()+3;st.error('Sai mật khẩu.')
    st.stop()
if st.sidebar.button('Đăng xuất'):
    st.session_state.clear();st.rerun()
phase=st.sidebar.radio('Giai đoạn',PHASES,format_func=str.title)
include_names=st.sidebar.checkbox('Bao gồm tên/biệt danh trong bảng và file xuất',value=False)
if include_names:st.sidebar.warning('Chỉ xuất định danh nếu thực sự cần và được phép.')
st.button('Làm mới dữ liệu')
try:q,counts,headers,rows,configs=snapshot(phase,include_names)
except Exception:st.error('Không đọc được TiDB. Kiểm tra secrets và schema V3.');st.stop()
target=q['target_a']+q['target_b'];primary=sum(counts[g]['primary'] for g in 'AB');completed=sum(counts[g]['completed'] for g in 'AB');assigned=sum(counts[g]['assigned'] for g in 'AB')
a,b,c,d=st.columns(4);a.metric('Quota chính',f'{primary}/{target}');b.metric('Đã phân nhóm',assigned);c.metric('Đã nộp (mọi mẫu)',completed);d.metric('Chưa phân nhóm',len(rows)-assigned)
st.progress(min(1,primary/target) if target else 0)
st.subheader('Phân nhóm và số suất')
for g,col in zip('AB',st.columns(2)):
    x=counts[g];t=q['target_'+g.lower()];col.markdown('**'+('A · Có nhãn AI' if g=='A' else 'B · Không nhãn AI')+'**');col.metric('Mẫu chính',f"{x['primary']}/{t}");col.progress(min(1,x['primary']/t) if t else 0);col.write(f"Đang giữ suất: {x['reserved']} · Hết hạn: {x['expired']} · Bổ sung: {x['extra']}")
    col.caption(f"Tỷ lệ hoàn thành trên số đã phân: {x['completed']/x['assigned']:.1%}" if x['assigned'] else 'Chưa có người được phân nhóm')
st.caption('Hết hạn không đồng nghĩa bỏ dở vĩnh viễn. Người quay lại vẫn giữ nhóm cũ. Mẫu bổ sung lưu riêng, không tự loại. Người rút lui đã xóa không còn trong số đếm.')
st.subheader('Dữ liệu và kiểm tra chất lượng')
flagged=sum(bool(r['quality_flags']) and r['completed']==1 for r in rows);st.write(f'{flagged} lượt đã nộp có cờ kiểm tra; chưa tự động loại mẫu.')
st.dataframe(rows if rows else {h:[] for h in headers},use_container_width=True,hide_index=True)
try:
    safe_csv=csv_text(headers,rows);xlsx=workbook_bytes(csv_text(headers,rows,safe=False),configs,QUALITY_LABELS,phase)
    x,y=st.columns(2);x.download_button('Tải CSV',safe_csv,f'responses_v3_{phase}.csv','text/csv',use_container_width=True);y.download_button('Tải Excel (5 sheets)',xlsx,f'responses_v3_{phase}.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',use_container_width=True)
except Exception:st.error('Không tạo được file xuất.');
