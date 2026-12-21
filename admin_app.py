"""Private dashboard for V3.1 and historical V3.0, separate exports."""
import secrets,time,streamlit as st
from v31_config import PHASES
import v31_export as new
import export_data as old
from survey_excel_runtime import workbook_bytes as old_workbook
st.set_page_config(page_title='Research Admin V3.1',page_icon='📊',layout='wide')
st.title('Research Admin · V3.1')
try:expected=str(st.secrets['admin_password'])
except Exception:st.error('Chưa cấu hình quyền quản trị.');st.stop()
if len(expected)<16:st.error('Mật khẩu quản trị chưa đủ mạnh.');st.stop()
if not st.session_state.get('admin_ok'):
    if time.monotonic()<st.session_state.get('retry_after',0):st.warning('Vui lòng thử lại sau ít giây.');st.stop()
    with st.form('login'):
        password=st.text_input('Mật khẩu quản trị',type='password');ok=st.form_submit_button('Đăng nhập')
    if ok:
        if secrets.compare_digest(password.encode(),expected.encode()):st.session_state['admin_ok']=True;st.rerun()
        else:st.session_state['retry_after']=time.monotonic()+3;st.error('Sai mật khẩu.')
    st.stop()
if st.sidebar.button('Đăng xuất'):st.session_state.clear();st.rerun()
version=st.sidebar.radio('Phiên bản bảng hỏi',['V3.1 – mới','V3.0 – dữ liệu cũ'])
phase=st.sidebar.radio('Giai đoạn',PHASES,format_func=str.title);st.button('Làm mới dữ liệu')
is_new=version.startswith('V3.1')
try:q,counts,headers,rows,configs=new.snapshot(phase) if is_new else old.snapshot(phase,False)
except Exception as exc:print('[ADMIN]',type(exc).__name__,getattr(exc,'errno',None),flush=True);st.error('Không đọc được dữ liệu. Kiểm tra database và quyền đọc.');st.stop()
target=q['target_a']+q['target_b'];primary=sum(counts[g]['primary'] for g in 'AB');done=sum(counts[g]['completed'] for g in 'AB');assigned=sum(counts[g]['assigned'] for g in 'AB')
a,b,c,d=st.columns(4);a.metric('Mẫu chính',f'{primary}/{target}');b.metric('Đã phân nhóm',assigned);c.metric('Đã nộp',done);d.metric('Sàng lọc không đạt' if is_new else 'Chưa phân nhóm',sum(r['stage']=='screenout' for r in rows) if is_new else len(rows)-assigned)
st.progress(min(1,primary/target) if target else 0)
for g,col in zip('AB',st.columns(2)):
    x=counts[g];t=q['target_'+g.lower()]
    col.subheader('A · Có nhãn AI' if g=='A' else 'B · Không nhãn AI')
    col.metric('Mẫu chính',f"{x['primary']}/{t}");col.progress(min(1,x['primary']/t) if t else 0);col.caption(f"Đang giữ: {x['reserved']} · Hết hạn: {x['expired']} · Bổ sung: {x['extra']}")
st.caption('Dữ liệu theo phiên bản và giai đoạn; không tự động loại các mẫu có cờ kiểm tra.')
st.subheader('Dữ liệu và kiểm tra chất lượng')
st.write(f"{sum(bool(r['quality_flags']) and r['completed']==1 for r in rows)} mẫu đã nộp có cờ xem xét.")
st.dataframe(rows if rows else {h:[] for h in headers},use_container_width=True,hide_index=True)
try:
    if is_new:csv_data=new.csv_text(headers,rows);xlsx=new.workbook_bytes(headers,rows,configs,phase,counts);prefix='v31'
    else:csv_data=old.csv_text(headers,rows);xlsx=old_workbook(old.csv_text(headers,rows,safe=False),configs,old.QUALITY_LABELS,phase);prefix='v30'
    x,y=st.columns(2);x.download_button('Tải CSV',csv_data,f'responses_{prefix}_{phase}.csv','text/csv',use_container_width=True);y.download_button('Tải Excel (5 sheets)',xlsx,f'responses_{prefix}_{phase}.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',use_container_width=True)
except Exception as exc:print('[EXPORT]',type(exc).__name__,flush=True);st.error('Không tạo được file xuất.')
