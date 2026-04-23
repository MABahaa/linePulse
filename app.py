import streamlit as st
import requests
import pandas as pd
import time
import plotly.express as px

API_URL = "http://127.0.0.1:8000"

st.set_page_config(page_title="LinePulse", page_icon="⚡", layout="wide")

st.markdown("""
<style>
.stApp {
    background-color: #f8f9fa;
    color: #000000;
}
.sidebar .sidebar-content {
    background-color: #ffffff;
}
h1, h2, h3, h4 {
    color: #000000;
}
.pulse-red {
    color: #e50000;
}
.stButton>button {
    border-radius: 5px;
    font-weight: bold;
}
.header-title span {
    font-size: 2.5rem;
    font-weight: 900;
}
</style>
""", unsafe_allow_html=True)

# Initialize session state
if 'splash_done' not in st.session_state:
    st.session_state.splash_done = False
if 'session_id' not in st.session_state:
    st.session_state.session_id = None
if 'user_info' not in st.session_state:
    st.session_state.user_info = None

# Splash screen
if not st.session_state.splash_done:
    placeholder = st.empty()
    with placeholder.container():
        st.markdown("<br><br><br><br><br>", unsafe_allow_html=True)
        st.markdown(
            """
            <div style="text-align: center;">
                <div class="header-title">
                    <span style="color: black;">Line</span><span class="pulse-red">Pulse</span>
                </div>
                <h4 style="color: gray; margin-top: 10px;">Powered by Process Engineers Team</h4>
                <br><br>
                <div style="font-size: 50px;">⚡</div>
            </div>
            """,
            unsafe_allow_html=True
        )
    time.sleep(3)
    st.session_state.splash_done = True
    placeholder.empty()
    st.rerun()


def make_api_request(method, endpoint, **kwargs):
    """Helper to make authenticated API requests."""
    cookies = {}
    if st.session_state.session_id:
        cookies['session_id'] = st.session_state.session_id

    url = f"{API_URL}{endpoint}"
    if method == "GET":
        return requests.get(url, cookies=cookies, **kwargs)
    elif method == "POST":
        return requests.post(url, cookies=cookies, **kwargs)
    elif method == "DELETE":
        return requests.delete(url, cookies=cookies, **kwargs)
    return None


def check_session():
    """Check if current session is valid."""
    if not st.session_state.session_id:
        return False
    try:
        r = make_api_request("GET", "/me")
        if r.status_code == 200:
            st.session_state.user_info = r.json()
            return True
    except:
        pass
    st.session_state.session_id = None
    st.session_state.user_info = None
    return False


# Login screen
if not check_session():
    st.markdown(
        """
        <div style="text-align: left; padding-left: 20px;">
            <div class="header-title" style="font-size: 2rem;">
                <span style="color: black;">Line</span><span class="pulse-red">Pulse</span>
            </div>
            <p style="color: gray;">Powered by Process Engineers Team</p>
        </div>
        """,
        unsafe_allow_html=True
    )
    st.markdown("---")

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        tab_login, tab_register = st.tabs(["Login", "Register"])

        with tab_login:
            st.subheader("Login")
            username = st.text_input("Username", key="login_username")
            password = st.text_input("Password", type="password", key="login_password")

            if st.button("Log In", use_container_width=True):
                if not username or not password:
                    st.error("Please enter username and password")
                else:
                    try:
                        r = requests.post(f"{API_URL}/login", json={
                            "username": username,
                            "password": password
                        })
                        if r.status_code == 200:
                            data = r.json()
                            st.session_state.session_id = r.cookies.get('session_id')
                            st.session_state.user_info = data.get('user')
                            st.success("Login successful!")
                            time.sleep(0.5)
                            st.rerun()
                        else:
                            error = r.json().get('detail', 'Login failed')
                            st.error(error)
                    except Exception as e:
                        st.error(f"Connection error. Is the backend running? ({e})")

        with tab_register:
            st.subheader("Register")
            st.info("New users need admin approval before they can login.")
            reg_username = st.text_input("Username", key="reg_username")
            reg_password = st.text_input("Password", type="password", key="reg_password")
            reg_name = st.text_input("Full Name", key="reg_name")
            reg_role = st.selectbox("Role", ["technician", "engineer"], key="reg_role")

            if st.button("Register", use_container_width=True):
                # Validate all fields
                if not reg_username or not reg_username.strip():
                    st.error("Please enter a username")
                elif len(reg_username.strip()) < 3:
                    st.error("Username must be at least 3 characters")
                elif not reg_password or len(reg_password) < 6:
                    st.error("Password must be at least 6 characters")
                elif not reg_name or not reg_name.strip():
                    st.error("Please enter your full name")
                else:
                    try:
                        r = requests.post(f"{API_URL}/register", json={
                            "username": reg_username.strip().lower(),
                            "password": reg_password,
                            "full_name": reg_name.strip(),
                            "role": reg_role
                        })
                        if r.status_code == 201:
                            st.success("Registration submitted! Wait for admin approval.")
                        else:
                            error = r.json().get('detail', 'Registration failed')
                            st.error(error)
                    except Exception as e:
                        st.error(f"Connection error: {e}")

    st.stop()


# Sidebar Navigation
sidebar_html = """
    <div style="text-align: left;">
        <span style="color: black; font-size: 1.5rem; font-weight: bold;">Line</span><span style="color: #e50000; font-size: 1.5rem; font-weight: bold;">Pulse</span>
        <p style="color: gray; font-size: 0.8rem; margin-top: -5px;">Powered by Process Engineers Team</p>
    </div>
"""
st.sidebar.markdown(sidebar_html, unsafe_allow_html=True)
st.sidebar.markdown("---")

# Show admin page only for admins
nav_pages = ["Configuration", "Time Study", "Flow Analysis", "KPIs", "Master Data"]
if st.session_state.user_info and st.session_state.user_info.get('role') == 'admin':
    nav_pages.insert(0, "Admin")
page = st.sidebar.radio("Navigation", nav_pages)

st.sidebar.markdown("---")
if st.session_state.user_info:
    st.sidebar.write(f"**👤 {st.session_state.user_info.get('full_name', 'User')}**")
    st.sidebar.caption(f"Role: {st.session_state.user_info.get('role', 'N/A').title()}")
if st.sidebar.button("Log out"):
    try:
        make_api_request("POST", "/logout")
    except:
        pass
    st.session_state.session_id = None
    st.session_state.user_info = None
    st.rerun()

# Helpers
@st.cache_data(ttl=5)
def fetch_models():
    try:
        r = make_api_request("GET", "/models")
        if r and r.status_code == 200:
            return r.json()
        return []
    except:
        return []

@st.cache_data(ttl=5)
def fetch_stations(stage=None, model_id=None):
    try:
        url = "/stations"
        params = []
        if stage:
            params.append(f"stage={stage}")
        if model_id is not None:
            params.append(f"model_id={model_id}")
        if params:
            url += "?" + "&".join(params)
        r = make_api_request("GET", url)
        if r and r.status_code == 200:
            return r.json()
        return []
    except:
        return []

if page == "Admin":
    st.header("Admin Panel")

    # Tabs for different admin functions
    tab_users, tab_pending = st.tabs(["All Users", "Pending Approvals"])

    with tab_users:
        st.subheader("All Users")
        try:
            res = make_api_request("GET", "/admin/users")
            if res and res.status_code == 200:
                users = res.json()
                if users:
                    for u in users:
                        status_color = "green" if u['status'] == 'approved' else ("red" if u['status'] == 'rejected' else "orange")
                        st.markdown(f"**{u['username'] or 'N/A'}** ({u['full_name']}) - Role: {u['role'].title()} - Status: :{status_color}[{u['status']}]")
                else:
                    st.info("No users found")
            elif res and res.status_code == 401:
                st.error("Session expired. Please login again.")
                st.session_state.session_id = None
                st.rerun()
            else:
                st.error("Failed to fetch users")
        except Exception as e:
            st.error(f"Error: {e}")

    with tab_pending:
        st.subheader("Pending User Approvals")
        try:
            res = make_api_request("GET", "/admin/pending-users")
            if res and res.status_code == 200:
                pending_users = res.json()
                if pending_users:
                    for u in pending_users:
                        with st.container():
                            col1, col2, col3 = st.columns([3, 1, 1])
                            with col1:
                                st.markdown(f"**{u['username']}** - {u['full_name']} ({u['role'].title()})")
                            with col2:
                                if st.button("✓ Approve", key=f"approve_{u['id']}"):
                                    res2 = make_api_request("POST", f"/admin/approve/{u['id']}")
                                    if res2 and res2.status_code == 200:
                                        st.success(f"Approved {u['username']}")
                                        st.cache_data.clear()
                                        st.rerun()
                                    elif res2 and res2.status_code == 401:
                                        st.error("Session expired. Please login again.")
                                        st.session_state.session_id = None
                                        st.rerun()
                                    else:
                                        st.error("Failed to approve user")
                            with col3:
                                if st.button("✗ Reject", key=f"reject_{u['id']}"):
                                    res2 = make_api_request("POST", f"/admin/reject/{u['id']}")
                                    if res2 and res2.status_code == 200:
                                        st.success(f"Rejected user")
                                        st.cache_data.clear()
                                        st.rerun()
                                    elif res2 and res2.status_code == 401:
                                        st.error("Session expired. Please login again.")
                                        st.session_state.session_id = None
                                        st.rerun()
                                    else:
                                        st.error("Failed to reject user")
                            st.markdown("---")
                else:
                    st.info("No pending users awaiting approval")
            elif res and res.status_code == 401:
                st.error("Session expired. Please login again.")
                st.session_state.session_id = None
                st.rerun()
            else:
                st.error("Failed to fetch pending users")
        except Exception as e:
            st.error(f"Error: {e}")

elif page == "Master Data":
    st.header("Master Data")
    tabs = st.tabs(["Add Model / Station", "Upload Excel"])
    with tabs[0]:
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Add Model")
            model_name = st.text_input("Model Name")
            if st.button("Save Model"):
                if not model_name or not model_name.strip():
                    st.error("Please enter a model name")
                else:
                    res = make_api_request("POST", "/models", json={"name": model_name.strip()})
                    if res and res.status_code in [200, 201]:
                        st.success("Model saved!")
                        st.cache_data.clear()
                    elif res and res.status_code == 401:
                        st.error("Session expired. Please login again.")
                        st.session_state.session_id = None
                        st.rerun()
                    else:
                        st.error("Failed to save model")

        with c2:
            st.subheader("Add Station")
            models = fetch_models()
            model_options = {"Unassigned": None}
            model_options.update({m['name']: m['id'] for m in models})
            st_name = st.text_input("Station Name")
            st_stage = st.selectbox("Stage", ["Assembly", "Subline", "Test", "Packing"], key='md_stg')
            st_res = st.selectbox("Resource Type", ["Manpower", "Machine Jig"])
            st_count = st.number_input("Resource Count", min_value=1, value=1)
            dev_count = st.number_input("Devices Count (if Machine)", min_value=1, value=1)
            selected_assign_model = st.selectbox("Assign to Model", options=list(model_options.keys()))
            station_sequence = st.number_input("Sequence", min_value=1, value=1)

            if st.button("Save Station"):
                if not st_name or not st_name.strip():
                    st.error("Please enter a station name")
                else:
                    payload = {
                        "name": st_name.strip(),
                        "stage": st_stage,
                        "resource_type": st_res,
                        "resource_count": st_count,
                        "devices_count": dev_count
                    }
                    if model_options[selected_assign_model] is not None:
                        payload["model_id"] = model_options[selected_assign_model]
                        payload["sequence"] = station_sequence
                    res = make_api_request("POST", "/stations", json=payload)
                    if res and res.status_code in [200, 201]:
                        st.success("Station saved!")
                        st.cache_data.clear()
                    elif res and res.status_code == 401:
                        st.error("Session expired. Please login again.")
                        st.session_state.session_id = None
                        st.rerun()
                    else:
                        st.error("Failed to save station")
    with tabs[1]:
        st.subheader("Upload Master Data (Excel)")
        uploaded_file = st.file_uploader("Choose an Excel file", type=["xlsx", "xls"])
        if uploaded_file is not None:
             if st.button("Upload"):
                 files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
                 cookies = {'session_id': st.session_state.session_id} if st.session_state.session_id else {}
                 res = requests.post(f"{API_URL}/upload-master-data", files=files, cookies=cookies)
                 if res.status_code == 200:
                     st.success("Excel data uploaded successfully")
                     st.cache_data.clear()
                 elif res.status_code == 401:
                     st.error("Session expired. Please login again.")
                     st.session_state.session_id = None
                     st.rerun()
                 else:
                     error = res.json().get('detail', 'Upload failed')
                     st.error(error)

elif page == "Configuration":
    st.header("Configuration")
    st.info("System configuration options can be defined here.")

elif page == "Time Study":
    st.header("Time Study")
    models = fetch_models()
    if not models:
        st.warning("Please add Master Data first.")
        st.stop()
        
    c1, c2 = st.columns(2)
    with c1:
        model_opts = {m['name']: m['id'] for m in models}
        selected_model_name = st.selectbox("Select Model", options=list(model_opts.keys()))
        selected_model_id = model_opts[selected_model_name]
    
    stages = ["Assembly", "Subline", "Test", "Packing"]
    selected_stage = st.radio("Select Stage", stages, horizontal=True)
    
    stations = fetch_stations(selected_stage, selected_model_id)
    if not stations:
         st.warning("No stations assigned to this model for this stage.")
         st.stop()
         
    station_opts = {s['name']: s['id'] for s in stations}
    c_st1, c_st2, c_st3 = st.columns(3)
    
    with c_st1:
        selected_st_name = st.selectbox("Select Station", options=list(station_opts.keys()))
        selected_st_id = station_opts[selected_st_name]
    
    # Retrieve station details
    st_detail = next((s for s in stations if s['id'] == selected_st_id), None)
    
    with c_st2:
        st_res = st.selectbox("Station Resource", ["Manpower", "Machine Jig"], index=0 if st_detail['resource_type']=="Manpower" else 1)
        
    with c_st3:
        if st_res == "Manpower":
             st_count = st.number_input("Manpower Count", min_value=1, value=st_detail['resource_count'])
             dev_count = 1
             st.write("Devices: N/A")
        else:
             st_count = st.number_input("Jig Count", min_value=1, value=st_detail['resource_count'])
             dev_count = st.number_input("Devices Count", min_value=1, value=st_detail['devices_count'])

    st.markdown("---")
    
    if 'current_station_id' not in st.session_state:
        st.session_state.current_station_id = selected_st_id
        
    if st.session_state.current_station_id != selected_st_id:
         st.session_state.current_station_id = selected_st_id
         st.session_state.records = []
         st.session_state.is_running = False
         st.session_state.start_time = None
         st.session_state.elapsed_time = 0.0

    if 'records' not in st.session_state:
        st.session_state.records = []
    if 'is_running' not in st.session_state:
        st.session_state.is_running = False
    if 'start_time' not in st.session_state:
        st.session_state.start_time = None
    if 'elapsed_time' not in st.session_state:
        st.session_state.elapsed_time = 0.0

    def format_timer(total_seconds: float) -> str:
        seconds = max(0, int(total_seconds))
        minutes, seconds = divmod(seconds, 60)
        return f"{minutes:02d}:{seconds:02d}"

    if st.session_state.is_running and st.session_state.start_time is not None:
        current_elapsed = time.time() - st.session_state.start_time
    else:
        current_elapsed = st.session_state.elapsed_time
        
    timer_placeholder = st.empty()
    timer_placeholder.metric("Live Timer", format_timer(current_elapsed))

    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("▶ Start Timer", use_container_width=True, disabled=st.session_state.is_running):
             st.session_state.start_time = time.time()
             st.session_state.elapsed_time = 0.0
             st.session_state.is_running = True
             st.rerun()

    with col2:
        if st.button("⏹ Stop Timer", use_container_width=True, disabled=not st.session_state.is_running):
             elapsed = time.time() - st.session_state.start_time if st.session_state.start_time is not None else st.session_state.elapsed_time
             st.session_state.elapsed_time = elapsed
             st.session_state.is_running = False
             st.session_state.start_time = None
             if len(st.session_state.records) < 5:
                 st.session_state.records.append(round(elapsed, 2))
             st.rerun()
                 
    with col3:
        if st.button("🔄 Reset Timer", use_container_width=True):
            st.session_state.records = []
            st.session_state.is_running = False
            st.session_state.start_time = None
            st.session_state.elapsed_time = 0.0
            st.rerun()

    if st.session_state.is_running and st.session_state.start_time is not None:
        time.sleep(1)
        st.rerun()

    st.write("### Recorded Times (s)")
    cols = st.columns(5)
    for i in range(5):
        val = st.session_state.records[i] if i < len(st.session_state.records) else 0.0
        cols[i].metric(f"Record {i+1}", f"{val:.2f}s")
        if i < len(st.session_state.records):
             if cols[i].button("Delete", key=f"del_{i}"):
                 st.session_state.records.pop(i)
                 st.rerun()

    st.markdown("---")
    avg_ct = 0
    final_ct = 0
    uph = 0
    
    if len(st.session_state.records) > 0:
        avg_ct = sum(st.session_state.records) / len(st.session_state.records)
        final_ct = avg_ct * 1.05
        uph = 3600 / final_ct if final_ct > 0 else 0
        
    c1, c2, c3 = st.columns(3)
    c1.metric("Avg CT", f"{avg_ct:.2f} s")
    c2.metric("Final CT (+5%)", f"{final_ct:.2f} s")
    c3.metric("UPH", f"{uph:.2f}")
        
    comment = st.text_input("Comment")
    
    c_btn1, c_btn2 = st.columns(2)
    with c_btn1:
        if st.button("Save Record", type="primary", use_container_width=True):
            if not st.session_state.records:
                st.error("No records to save.")
            else:
                payload = {
                    "model_id": selected_model_id,
                    "station_id": selected_st_id,
                    "stage": selected_stage,
                    "records": st.session_state.records,
                    "comment": comment
                }
                res = make_api_request("POST", "/time-study", json=payload)
                if res and res.status_code in [200, 201]:
                    st.success("Saved successfully!")
                    st.session_state.records = []
                elif res and res.status_code == 401:
                    st.error("Session expired. Please login again.")
                    st.session_state.session_id = None
                    st.rerun()
                else:
                    error = res.json().get('detail', 'Failed to save') if res else 'Connection error'
                    st.error(error)

    with c_btn2:
        if st.button("Next Station", use_container_width=True):
             st.info("Please select the next station from the dropdown above.")

elif page == "Flow Analysis":
    st.header("Flow Analysis")
    models = fetch_models()
    if not models:
         st.warning("No models found")
         st.stop()

    model_opts = {m['name']: m['id'] for m in models}
    selected_model_name = st.selectbox("Select Model", options=list(model_opts.keys()))
    selected_model_id = model_opts[selected_model_name]

    stages = ["Assembly", "Subline", "Test", "Packing"]
    selected_stage = st.radio("Select Stage", stages, horizontal=True)

    try:
        res = make_api_request("GET", f"/time-study/{selected_model_id}?stage={selected_stage}")
        if res and res.status_code == 200:
            records = res.json()
            if not records:
                st.info("No time study data for this stage.")
            else:
                df = pd.DataFrame(records)
                stations_data = {s['id']: s for s in fetch_stations(model_id=selected_model_id)}
                df['Station Name'] = df['station_id'].apply(lambda id: stations_data.get(id, {}).get('name', 'Unknown'))
                
                min_uph = df['uph'].min()
                
                st.write("### Stations Flow")
                
                # Flow visualization
                flow_cols = st.columns(len(df) * 2 - 1)
                
                col_idx = 0
                for idx, row in df.iterrows():
                    color = "red" if row['uph'] == min_uph else "black"
                    bg_color = "#ffcccc" if row['uph'] == min_uph else "#f0f0f0"
                    
                    with flow_cols[col_idx]:
                        with st.popover(f"Station {idx+1}", use_container_width=True):
                            st.write(f"**Name:** {row['Station Name']}")
                            st.write(f"**CT:** {row['final_ct']:.2f}")
                            st.write(f"**UPH:** {row['uph']:.2f}")
                            st.write(f"**Resource:** {stations_data.get(row['station_id'], {}).get('resource_type', '')}")
                            st.write(f"**Count:** {stations_data.get(row['station_id'], {}).get('resource_count', 1)}")
                            st.write(f"**Comment:** {row['comment'] or 'N/A'}")
                            
                        st.markdown(f"""
                        <div style="background-color: {bg_color}; padding: 10px; border-radius: 5px; border: 2px solid {color}; text-align: center;">
                            <h5 style="color: {color}; margin:0;">{row['Station Name']}</h5>
                        </div>
                        """, unsafe_allow_html=True)
                    
                    if col_idx + 1 < len(flow_cols):
                         with flow_cols[col_idx + 1]:
                             st.markdown(f"""
                             <div style="text-align:center; padding-top:20px;">
                                <div style="font-size:12px;">CT: {row['final_ct']:.1f}</div>
                                <div>➔</div>
                                <div style="font-size:12px; font-weight:bold;">UPH: {row['uph']:.0f}</div>
                             </div>
                             """, unsafe_allow_html=True)
                    col_idx += 2
        elif res and res.status_code == 401:
            st.error("Session expired. Please login again.")
            st.session_state.session_id = None
            st.rerun()
        else:
            st.error("Error fetching data.")
    except Exception as e:
        st.error(f"Backend issue: {e}")


elif page == "KPIs":
    st.header("KPI Dashboard")
    models = fetch_models()
    if not models:
         st.warning("No models found")
         st.stop()

    selected_model_name = st.selectbox("Select Model", options=[m['name'] for m in models])
    selected_model_id = next(m['id'] for m in models if m['name'] == selected_model_name)

    stages = ["Assembly", "Subline", "Test", "Packing"]
    selected_stage = st.radio("Select Stage", stages, horizontal=True)

    try:
        res = make_api_request("GET", f"/kpi/{selected_model_id}/{selected_stage}")
        if res and res.status_code == 200:
            kpis = res.json()
            if not kpis:
                st.info("No KPI data recorded yet.")
            else:
                curr = kpis[0]
                prev = kpis[1] if len(kpis) > 1 else curr

                c1, c2, c3 = st.columns(3)
                c1.metric("Stage UPH (Bottleneck)", f"{curr['stage_uph']:.0f}", f"{curr['stage_uph'] - prev['stage_uph']:.0f}")
                c2.metric("Manpower", f"{curr['manpower']}", f"{curr['manpower'] - prev['manpower']}")
                c3.metric("Stage UPPH", f"{curr['upph']:.2f}", f"{curr['upph'] - prev['upph']:.2f}")

                st.markdown("---")
                st.subheader("Historical Trends")
                df_trends = pd.DataFrame(kpis).sort_values("timestamp")
                if not df_trends.empty:
                    df_trends['timestamp'] = pd.to_datetime(df_trends['timestamp'])
                    
                    t1, t2, t3 = st.tabs(["Stage UPH", "Manpower", "Stage UPPH"])
                    
                    with t1:
                        fig_uph = px.line(df_trends, x="timestamp", y="stage_uph", markers=True, line_shape="spline")
                        fig_uph.update_traces(line_color="#e50000")
                        st.plotly_chart(fig_uph, use_container_width=True)
                    
                    with t2:
                        fig_mp = px.line(df_trends, x="timestamp", y="manpower", markers=True, line_shape="spline")
                        fig_mp.update_traces(line_color="#000000")
                        st.plotly_chart(fig_mp, use_container_width=True)
                    
                    with t3:
                        fig_upph = px.line(df_trends, x="timestamp", y="upph", markers=True, line_shape="spline")
                        st.plotly_chart(fig_upph, use_container_width=True)
        elif res and res.status_code == 401:
            st.error("Session expired. Please login again.")
            st.session_state.session_id = None
            st.rerun()
        else:
            st.error("Error fetching KPI data")
    except:
        st.error("Backend not reachable.")
