(() => {
  // The admin page is served by the staging API under /app/admin-training/.
  // Same-origin requests avoid pointing the dashboard at the separate static-site host.
  const API = window.TFAI_API_URL || window.location.origin;
  const $ = (id) => document.getElementById(id);
  const loginView=$("loginView"), dashboard=$("dashboardView");
  let token=sessionStorage.getItem("tfai_admin_session")||"";
  let records=[];
  const esc=(s)=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  async function api(path, options={}) {
    const headers={...(options.body instanceof FormData?{}:{"Content-Type":"application/json"}),...(options.headers||{})};
    if(token) headers.Authorization="Bearer "+token;
    const res=await fetch(API+path,{...options,headers});
    const data=await res.json().catch(()=>({detail:"Unexpected server response"}));
    if(!res.ok) throw new Error(typeof data.detail==="string"?data.detail:JSON.stringify(data.detail||data));
    return data;
  }
  function showLogin(message="") {loginView.hidden=false;dashboard.hidden=true;if(message)$("loginNotice").textContent=message;}
  function showDashboard(admin){loginView.hidden=true;dashboard.hidden=false;$("adminIdentity").textContent=admin.email;}
  async function loadOverview(){
    const data=await api("/api/admin/overview");
    const counts=data.records_by_status||{};
    $("countDraft").textContent=counts.draft||0;
    $("countPending").textContent=counts.pending_review||0;
    $("countApproved").textContent=counts.approved||0;
    const jobs=await api("/api/admin/training-jobs");
    $("countJobs").textContent=jobs.length;
    $("jobsList").innerHTML=jobs.length?jobs.map(j=>`<div class="job-item"><strong>Job #${j.id} · ${esc(j.status)}</strong>${esc(j.message)}<progress max="100" value="${j.progress||0}"></progress><span>${j.progress||0}%</span></div>`).join(""):"No training jobs yet.";
  }
  async function loadRecords(){
    records=await api("/api/admin/records");
    $("recordsBody").innerHTML=records.length?records.map(r=>`<tr><td>${esc(r.language)}</td><td>${esc(r.task_type)}</td><td><b>Q:</b> ${esc(r.prompt.slice(0,180))}<br><b>A:</b> ${esc(r.response.slice(0,180))}</td><td>${esc(r.status)}</td><td>${r.status==="pending_review"?`<button data-review="${r.id}" data-decision="approved">Approve</button><button class="secondary" data-review="${r.id}" data-decision="rejected">Reject</button><button class="secondary" data-review="${r.id}" data-decision="quarantined">Quarantine</button>`:"—"}</td></tr>`).join(""):'<tr><td colspan="5">No training records saved yet.</td></tr>';
  }
  async function enter(){
    const me=await api("/api/admin/auth/me");
    showDashboard(me);
    await Promise.all([loadOverview(),loadRecords()]);
  }
  $("loginForm").addEventListener("submit",async e=>{
    e.preventDefault();const b=$("loginButton");b.disabled=true;b.textContent="Signing in…";
    try{const d=await api("/api/admin/auth/login",{method:"POST",body:JSON.stringify({email:$("email").value,password:$("password").value})});token=d.access_token;sessionStorage.setItem("tfai_admin_session",token);await enter();}
    catch(err){token="";sessionStorage.removeItem("tfai_admin_session");$("loginNotice").textContent=err.message;}
    finally{b.disabled=false;b.textContent="Sign in securely";}
  });
  $("logoutButton").addEventListener("click",()=>{token="";sessionStorage.removeItem("tfai_admin_session");showLogin("You have signed out.");});
  $("recordForm").addEventListener("submit",async e=>{
    e.preventDefault();const status=$("recordStatus");status.textContent="Saving…";
    try{await api("/api/admin/records",{method:"POST",body:JSON.stringify({language:$("language").value,task_type:$("taskType").value,prompt:$("prompt").value,response:$("response").value})});$("recordForm").reset();status.textContent="Saved to the database. Record is pending review.";await Promise.all([loadRecords(),loadOverview()]);}
    catch(err){status.textContent=err.message;}
  });
  $("refreshRecords").addEventListener("click",async()=>{try{await Promise.all([loadRecords(),loadOverview()]);}catch(e){$("globalNotice").textContent=e.message;}});
  $("recordsBody").addEventListener("click",async e=>{
    const b=e.target.closest("[data-review]");if(!b)return;
    const id=b.dataset.review,decision=b.dataset.decision;
    const reviewer=""; // The API records the authenticated admin account as approver.
    const native=decision==="approved"?confirm("Optional: was this record also checked by a native speaker? Choose Cancel to leave this metadata unset."):false;
    try{await api("/api/admin/records/"+id+"/review",{method:"POST",body:JSON.stringify({decision,reviewer,native_review_attested:native})});await Promise.all([loadRecords(),loadOverview()]);}
    catch(err){alert(err.message);}
  });
  $("startTraining").addEventListener("click",async()=>{
    if(!confirm("Queue an SFT job using only strictly approved records? Production weights will not be changed."))return;
    try{await api("/api/admin/training-jobs",{method:"POST",body:"{}"});$("globalNotice").textContent="Training job queued. It will wait for an authenticated Colab worker.";await loadOverview();}
    catch(err){$("globalNotice").textContent=err.message;}
  });
  async function loadAudio(){
    const rows=await api("/api/admin/audio");
    $("audioList").innerHTML=rows.length?rows.map(a=>"<div class=\"job-item\"><strong>Audio #"+a.id+" · "+esc(a.language)+" · "+esc(a.status)+"</strong>"+esc(a.original_name)+" · "+a.size_bytes+" bytes"+(a.transcript?"<p>"+esc(a.transcript)+"</p>":"")+"</div>").join(""):"No audio uploads yet."; 
  }
  async function loadCandidates(){
    const rows=await api("/api/admin/candidates");
    $("candidateList").innerHTML=rows.length?rows.map(a=>"<div class=\"job-item\"><strong>"+esc(a.version)+" · "+esc(a.status)+"</strong>SHA-256: "+esc(a.sha256)+(a.status==="passed"?"<button data-stage=\""+a.id+"\">Activate on Staging</button>":a.status==="active_staging"?"<button class=\"secondary\" data-rollback=\""+a.id+"\">Rollback Staging model</button>":"")+"</div>").join(""):"No candidate models registered."; 
  }
  $("audioForm").addEventListener("submit",async e=>{
    e.preventDefault();const status=$("audioStatus");status.textContent="Uploading privately…";
    const file=$("audioFile").files[0];if(!file)return;
    const body=new FormData();body.append("file",file);
    try{await api("/api/admin/audio?language="+encodeURIComponent($("audioLanguage").value),{method:"POST",body});$("audioForm").reset();status.textContent="Audio stored privately. It is waiting for the Colab transcription worker.";await loadAudio();}
    catch(err){status.textContent=err.message;}
  });
  $("refreshCandidates").addEventListener("click",()=>loadCandidates().catch(e=>$("globalNotice").textContent=e.message));
  $("candidateList").addEventListener("click",async e=>{
    const stage=e.target.closest("[data-stage]");
    const rollback=e.target.closest("[data-rollback]");
    if(!stage&&!rollback)return;
    const id=stage?stage.dataset.stage:rollback.dataset.rollback;
    const action=stage?"stage":"rollback";
    if(!confirm(action==="stage"?"Load this evaluation-passing candidate into the Staging process only?":"Restore the original Staging base model now?"))return;
    try{await api("/api/admin/candidates/"+id+"/"+action,{method:"POST",body:"{}"});await loadCandidates();}
    catch(err){$("globalNotice").textContent=err.message;}
  });
  const originalEnter=enter;
  enter=async function(){await originalEnter();await Promise.all([loadAudio(),loadCandidates()]);};
  if(token) enter().catch(e=>{token="";sessionStorage.removeItem("tfai_admin_session");showLogin(e.message);});
})();
