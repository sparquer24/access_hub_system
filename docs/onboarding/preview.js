'use strict';
// This walkthrough keeps fictional applications in memory for one browser tab.
const root = document.querySelector('#content');
const h = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c]);
const button = (action, text, style = '') =>
  `<button type="button" class="${style}" data-action="${action}">${text}</button>`;
const submit = text => `<button class="primary" type="submit">${text}</button>`;
const back = () => button('admin', '← All invitations', 'link');
const titles = ['Personal information','Contact & address','Photo & documents','Face capture','Emergency contact','Job details','Review & submit'];
const files = {photo:'Profile photo',idFile:'Proof of identity'};
const prompts = [
  'Use the name shown on your identity document.',
  'We’ll use these details to contact you about your application.',
  'Add one file at a time. This preview uses example files.',
  'Cedar Works uses face recognition for attendance. You can request help instead.',
  'Who should we call if you need help at work?',
  'Your team has filled in your assignment. Suggest a correction if anything looks wrong.',
  'Check your information before sending it to Cedar Works.'
];
const statuses = {submitted:'Submitted',progress:'In progress',invited:'Invited',changes:'Needs changes',approved:'Approved',revoked:'Revoked'};
const poses = ['Look straight ahead','Turn slightly left','Turn slightly right','Lift your chin','Lower your chin'];
const sample = (name, dept, role, state, step = 0) => ({
  name, dept, role, state, step, email:name.split(' ')[0].toLowerCase()+'@example.com',
  birth:'1998-06-17',gender:'Female',phone:'+91 00000 00000', address:'12 Sample Road, Pune 411001',
  contact:'T. Rao',relation:'Sibling',emergency:'+91 00000 00001',
  photo:step > 2 || state === 'submitted',idFile:step > 2 || state === 'submitted',
  pose:state === 'submitted' ? 5 : 0, type:'Full time',joining:'2027-01-11',shift:'Day shift',
  correction:'', note:'', assisted:false
});
const list = [
  sample('Asha Rao','Engineering','Software engineer','submitted'),
  sample('Neha Shah','Operations','Coordinator','progress',2),
  sample('Riya Patel','Design','Product designer','invited'),
  sample('Mira Das','Engineering','Analyst','changes',2),
  sample('Anika Sen','Design','Researcher','approved',6)
];
list[1].photo = true;
Object.assign(list[3], {photo:true, pose:5, note:'The bottom of the ID is cut off. Please include all four corners.',fix:2,fixFile:'idFile'});
let person = list[2], page = 'admin', filter = '', search = '', editing = false;
const badge = p => `<span class="badge ${p.state}">${statuses[p.state]}</span>`;
const hint = p => ({
  submitted:p.correction ? 'Job correction to check' : p.assisted ? 'Attendance help requested' : 'Ready for your review',
  progress:`Step ${p.step+1} of 7 · ${p.step===2 && !p.idFile ? 'ID missing' : titles[p.step]}`,
  invited:'Waiting for employee', changes:(files[p.fixFile] || titles[p.fix])+' flagged', revoked:'Link disabled',
  approved:p.assisted?'Attendance help requested':p.pose===5?'Face enrollment processing':'Face enrolled'
})[p.state];
const wrap = inner => `<section class="panel sheet narrow">${inner}</section>`;
const title = text => `<h1 tabindex="-1">${h(text)}</h1>`;
const field = (key, label, value, type='text', wide=false, required=true) =>
  `<label class="${wide?'wide':''}">${label}<input name="${key}" type="${type}" value="${h(value)}" ${required?'required':''} maxlength="${type==='tel'?24:160}"></label>`;
const choose = (key,label,choices,value) =>
  `<label>${label}<select name="${key}">${choices.map(c=>`<option ${c===value?'selected':''}>${h(c)}</option>`).join('')}</select></label>`;
const textArea = (key,label,value,required=false) =>
  `<label class="wide">${label}<textarea name="${key}" rows="3" maxlength="500" ${required?'required':''}>${h(value)}</textarea></label>`;
function entries(){
  const rows = list.map((p,i)=>{
    if ((filter && filter!==p.state) || ![p.name,p.dept,p.email].join(' ').toLowerCase().includes(search.toLowerCase().trim())) return '';
    const initials = p.name.trim().split(/\s+/).slice(0,2).map(word=>word[0]).join('');
    return `<article class="entry">
      <div class="person"><span class="avatar" aria-hidden="true">${h(initials)}</span><strong>${h(p.name)}</strong></div>
      <span class="department muted">${h(p.dept)}</span>${badge(p)}
      <small>${h(hint(p))}</small>
      ${button('detail:'+i,p.state==='submitted'?'Review':'View',p.state==='submitted'?'primary':'')}
    </article>`;
  }).join('');
  return rows || '<p class="empty">No matching invitations. Try a different name or status.</p>';
}
function dashboard(){
  const count = list.filter(p=>p.state==='submitted').length;
  return `<div class="between page-title"><div><div class="eyebrow">Employees</div>${title('Onboarding')}
    <p>${count ? `${count} ${count===1?'application needs':'applications need'} your review.` : 'You’re up to date on reviews.'}</p></div>
    ${button('invite','<span aria-hidden="true">＋</span> Invite employee','primary')}</div>
    <section class="panel queue" aria-label="Invitations">
      <div class="tools"><label class="search">
        <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="2"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
        <input type="search" id="search" aria-label="Search name or department" placeholder="Name or department" value="${h(search)}"></label>
        <select id="filter" aria-label="Filter by status"><option value="">All statuses (${list.length})</option>
          ${Object.entries(statuses).map(([key,name])=>`<option value="${key}" ${filter===key?'selected':''}>${name} (${list.filter(p=>p.state===key).length})</option>`).join('')}
        </select>
      </div>
      <div class="entry head" aria-hidden="true"><span>Employee</span><span>Department</span><span>Status</span><span>Next step</span><span>Action</span></div>
      <div id="rows" aria-live="polite">${entries()}</div>
    </section>`;
}
function invite(){
  return wrap(`${back()}${title('Invite an employee')}<p>Prefill the job details once. The employee will confirm them.</p>
    <form id="invite" autocomplete="off"><div class="fields">
      ${field('name','Full name','Tara Roy')}${field('email','Invitation email','tara@example.com','email')}
      ${choose('dept','Department',['Engineering','Design','Operations'])}${field('role','Designation','Product analyst')}
      ${field('joining','Joining date','2027-01-11','date')}${choose('type','Employment type',['Full time','Part time','Contract','Intern'])}
      ${choose('shift','Shift',['Day shift','Night shift'])}
    </div>
    <div class="note">Cedar Works requires a profile photo and proof of identity. The personal link expires in 7 days.</div>
    <div class="buttons">${button('admin','Cancel')}${submit('Create link')}</div></form>`);
}
function overview(p){
  const submitted = p.state==='submitted';
  const share = p.state==='invited';
  const attention = p.state==='changes';
  return wrap(`${back()}<div class="between">${title(p.name)}${badge(p)}</div>
    <p>${h(p.dept)} · ${h(p.role)}</p>
    ${submitted?`<div class="note">Check each section before approval. ${p.assisted?'Arrange attendance help separately.':''}</div>
      ${summary(p,false)}
      <form id="approve"><label class="check"><input type="checkbox" required>I checked the documents and job assignment.</label>
      <div class="buttons">${button('request','Request changes')}${submit('Approve employee')}</div></form>`:
    `<div class="${attention?'warn':'note'}">${h(hint(p))}${attention?' · '+h(p.note):''}</div>
     ${share?`<div class="item"><h2>Personal invitation</h2><p>${h(p.email)} · Expires in 7 days</p>
       <small>Link delivery is simulated. Open the preview to see what the employee receives.</small>
       <div class="buttons">${button('copy','Copy sample link')}${button('send','Send by email','primary')}</div>
       <div id="delivery" role="status"></div></div>`:''}
     ${p.state==='progress'?`<div class="item"><h2>Checklist</h2><p>Profile photo · ${p.photo?'Added':'Missing'}</p><p>Proof of identity · ${p.idFile?'Added':'Missing'}</p><p>Face capture · ${h(faceText(p))}</p></div>`:''}
     ${['invited','changes','progress'].includes(p.state)?`<div class="buttons">${button('revoke','Revoke link','link')}${button('employee','Preview as employee')}</div>`:''}
     ${p.state==='approved'?'<p class="item">Approval recorded in this preview. Sign-in access is managed separately.</p>':''}`}`);
}
function request(p){
  return wrap(`${button('detail','← Review','link')}${title('Request a correction')}<p>${h(p.name)} will go straight to the flagged section.</p>
    <form id="request"><div class="fields">${choose('section','Item to correct',[...titles.slice(0,2),...Object.values(files),...titles.slice(3,6)],files.idFile)}
    ${textArea('note','What needs to change?','',true)}</div>
    <div class="buttons">${button('detail','Cancel')}${submit('Send request')}</div></form>`);
}
function faceText(p){
  return p.assisted ? 'Attendance help requested' : p.pose===5?'5 views captured':`${p.pose} of 5 views`;
}
function summary(p,employee){
  const sections = [
    [p.name,p.birth,p.gender],
    [p.email,p.phone,p.address],
    [p.photo?'Profile photo added':'Profile photo missing',p.idFile?'Proof of identity added':'Proof of identity missing'],
    [faceText(p)],
    [p.contact,p.relation,p.emergency],
    [p.dept,p.role,p.type,p.joining,p.shift]
  ];
  return sections.map((items,i)=>`<section class="item">
    <div class="between"><h2>${titles[i]}</h2>${employee&&(!p.note||i===p.fix)?button('edit:'+i,'Edit','link'):''}</div>
    <p>${items.map(h).join(' · ')}</p>
    ${i===5&&p.correction?`<div class="warn">Suggested correction · ${h(p.correction)}</div>`:''}
  </section>`).join('');
}
function fileRow(p,key,label,formats){
  const locked=p.fixFile && p.fixFile!==key;
  return `<div class="item"><div class="between"><div><h2>${label}</h2><small>${p[key]?'✓ Sample added':formats+' · Up to 5 MB'}</small></div>
    ${locked?'<span class="badge approved">Accepted</span>':button('file:'+key,p[key]?'Remove':'Add sample')}</div></div>`;
}
function camera(p){
  const complete=p.assisted || p.pose===5;
  return `<div class="camera">
    ${complete?`<h2>${faceText(p)}</h2>${button('retry','Start over')}`:
    `<svg aria-hidden="true" viewBox="0 0 160 180" fill="none">
      <ellipse cx="80" cy="90" rx="69" ry="87" stroke="#8b79bd" stroke-width="2" stroke-dasharray="6 5"/>
      <g fill="#ccc5f2"><path d="M28 144Q80 99 132 144Q80 199 28 144"/><ellipse cx="80" cy="80" rx="34" ry="44"/></g>
      <g transform="translate(${[0,-12,12,0,0][p.pose]} ${[0,0,0,-11,11][p.pose]})" fill="#55498f"><circle cx="67" cy="74" r="3"/><circle cx="93" cy="74" r="3"/><path d="M70 94Q80 102 90 94" fill="none" stroke="#55498f" stroke-width="3" stroke-linecap="round"/></g>
    </svg>
    <small>View ${p.pose+1} of 5 · Simulated camera</small><h2>${poses[p.pose]}</h2>
    ${button('capture','Simulate capture','primary')}`}
  </div>${complete?'':button('assist','I need another option','link')}`;
}
function stepContent(p){
  switch (p.step){
    case 0: return `<div class="fields">
      ${field('name','Full name',p.name,'text',true)}
      ${field('birth','Date of birth',p.birth,'date')}
      ${choose('gender','Gender',['Female','Male','Other'],p.gender)}
      </div>`;
    case 1: return `<div class="fields"><label class="wide">Verified email<input type="email" value="${h(p.email)}" readonly></label>
      ${field('phone','Phone number',p.phone,'tel',true)}
      ${textArea('address','Home address, including postal code',p.address,true)}</div>`;
    case 2: return fileRow(p,'photo','Profile photo','JPG or PNG') + fileRow(p,'idFile','Proof of identity','PDF, JPG or PNG');
    case 3: return camera(p);
    case 4: return `<div class="fields">
      ${field('contact','Contact name',p.contact,'text',true)}
      ${field('relation','Relationship',p.relation)}
      ${field('emergency','Emergency phone',p.emergency,'tel')}</div>`;
    case 5: return `<div class="fields">${[['Department',p.dept],['Designation',p.role],['Employment type',p.type],['Joining date',p.joining],['Shift',p.shift]].map(([k,v])=>`<div><small>${k}</small><strong>${h(v)}</strong></div>`).join('')}
      <div><small>Employee code</small><strong>Assigned on approval</strong></div>
      ${textArea('correction','Suggest a correction (optional)',p.correction)}</div>`;
    case 6: return summary(p,true)+`<label class="check"><input required type="checkbox">I confirm that these details are accurate.</label>`;
  }
}
function wizard(p){
  if (['approved','submitted','revoked'].includes(p.state)){
    const [heading,body] = {
      submitted:['Submitted for review','Cedar Works will contact you if anything needs attention. You can close this page.'],
      approved:['Onboarding approved','Your team will contact you about your first day.'],
      revoked:['Link unavailable','Ask your hiring contact for a new invitation.']
    }[p.state];
    return wrap(`${title(heading)}<p>${body}</p><div class="buttons">${back()}</div>`);
  }
  if (p.state==='invited') return wrap(`<div class="eyebrow">Employee onboarding</div>${title('Welcome to Cedar Works')}
    <p>Have a profile photo, proof of identity and an emergency contact ready. You can ask for help if you can’t use a camera.</p>
    <div class="note">This preview simulates email verification. No code will be sent.</div>
    <div class="buttons">${button('start','Simulate verification & start','primary')}</div>`);
  const review = p.step===6;
  const next = review?'Submit for review':editing||p.note?'Return to review':'Continue →';
  return `<div class="wizard">
    <aside><h2>Cedar Works</h2>${titles.map((t,i)=>`<div class="step ${i===p.step?'current':i<p.step?'done':''}" ${i===p.step?'aria-current="step"':''}>
      <span class="num">${i<p.step?'✓':i+1}</span>${t}</div>`).join('')}</aside>
    <form class="panel sheet" id="step" autocomplete="off">
      <div class="between"><span class="eyebrow">Step ${p.step+1} of 7</span>${button('pause','Save & exit','link')}</div>
      <div class="meter" aria-hidden="true">${titles.map((_,i)=>`<span class="${i<=p.step?'filled':''}"></span>`).join('')}</div>
      ${title(titles[p.step])}<p>${prompts[p.step]}</p>
      ${p.note?`<div class="warn">Requested change · ${h(p.note)}</div>`:''}
      ${stepContent(p)}<div id="error" role="alert"></div>
      <div class="buttons">
        ${p.step>0&&!editing&&!p.note?button('prev','Back'):''}${p.step===3 && p.pose<5 && !p.assisted ? '' : submit(next)}
      </div>
    </form></div>`;
}
function render(keepPosition=false){
  const screens = {
    admin:dashboard, invite, detail:overview, request, employee:wizard,
    paused: p => wrap(`${title('Progress saved in this tab')}<p>Resume at ${h(titles[p.step])}. Reloading this preview clears sample changes.</p>
      <div class="buttons">${button('employee','Resume','primary')}</div>`),
    revoke: p => wrap(`${title('Revoke this invitation?')}<p>${h(p.name)} will lose access to this application.</p>
      <div class="buttons">${button('detail','Cancel')}${button('confirm','Revoke link','primary')}</div>`)
  };
  document.querySelectorAll('nav button').forEach(b=>{
    b.setAttribute('aria-pressed', (b.dataset.action==='employee')===['employee','paused'].includes(page));
  });
  root.innerHTML=screens[page](person);
  if(!keepPosition){
    window.scrollTo(0,0);
    root.querySelector('h1')?.focus({preventScroll:true});
  }
}
function save(){
  const form=document.querySelector('#step');
  if(form) Object.assign(person,Object.fromEntries(new FormData(form)));
}
function error(message){
  const el=document.querySelector('#error');
  el.className='warn';
  el.textContent=message;
  el.scrollIntoView({block:'nearest'});
}
root.addEventListener('input',e=>{
  if(e.target.id==='search'||e.target.id==='filter'){
    search=document.querySelector('#search').value;
    filter=document.querySelector('#filter').value;
    document.querySelector('#rows').innerHTML=entries();
  } else if(e.target.setCustomValidity) e.target.setCustomValidity('');
});
root.addEventListener('submit',e=>{
  e.preventDefault();
  const form=e.target;
  for(const field of form.elements){
    if(field.type==='tel' && (!/^\+?[0-9 ()-]+$/.test(field.value.trim()) || field.value.replace(/\D/g,'').length<7)){
      field.setCustomValidity('Enter a phone number with at least seven digits.');
      field.reportValidity();
      return;
    }
    if(field.required && !field.value.trim() && field.type!=='checkbox'){
      field.setCustomValidity('Enter a value.');
      field.reportValidity();
      return;
    }
  }
  const values=Object.fromEntries(new FormData(form));
  if(form.id==='invite'){
    person=Object.assign(sample(values.name,values.dept,values.role,'invited'),values);
    list.unshift(person);
    search=filter='';
    page='detail';
  } else if(form.id==='request'){
    person.fixFile=Object.keys(files).find(key=>files[key]===values.section);
    person.fix=person.fixFile ? 2 : titles.indexOf(values.section);
    if(person.fixFile) person[person.fixFile]=false;
    if(person.fix===3) { person.pose=0; person.assisted=false; }
    person.step=person.fix;
    person.note=values.note;
    person.state='changes';
    page='detail';
  } else if(form.id==='approve'){
    person.state='approved';
    page='detail';
  } else if(form.id==='step'){
    save();
    if(person.step===2 && (!person.photo||!person.idFile)) return error('Add the missing sample files to continue.');
    if(person.step===3 && person.pose<5 && !person.assisted) return error('Complete all five views or request another option.');
    if(person.step===6){
      person.state='submitted';
      person.note='';
      person.fixFile=null;
    } else person.step=editing||person.note ? 6 : person.step+1;
    editing=false;
  }
  render();
});
document.addEventListener('click',async e=>{
  const trigger=e.target.closest('[data-action]');
  if(!trigger) return;
  const [action,arg]=trigger.dataset.action.split(':');
  save();
  switch(action){
    case 'admin': case 'invite': case 'employee': case 'request': case 'revoke':
      page=action;
      break;
    case 'detail':
      if(arg!==undefined) { person=list[Number(arg)]; editing=false; }
      page='detail';
      break;
    case 'confirm': person.state='revoked'; page='detail'; break;
    case 'send':
      document.querySelector('#delivery').textContent='Simulated delivery to '+person.email;
      return;
    case 'copy': {
      const sampleUrl='https://example.invalid/onboard/sample';
      const status=document.querySelector('#delivery');
      try {
        await navigator.clipboard.writeText(sampleUrl);
        status.textContent='Sample link copied. It does not open a real invitation.';
      } catch { status.textContent='Sample link to copy · '+sampleUrl; }
      return;
    }
    case 'start': person.state='progress'; person.step=0; editing=false; break;
    case 'pause': page='paused'; break;
    case 'prev': person.step--; break;
    case 'edit': person.step=Number(arg); editing=true; break;
    case 'file': person[arg]=!person[arg]; break;
    case 'capture': person.pose++; break;
    case 'assist': person.pose=0; person.assisted=true; break;
    case 'retry': person.pose=0; person.assisted=false; break;
  }
  const inline=['file','capture','retry','assist'].includes(action);
  render(inline);
  if(inline){
    const target=root.querySelector(`[data-action="${trigger.dataset.action}"]`) || root.querySelector('[type=submit]');
    target?.focus({preventScroll:true});
    target?.scrollIntoView({block:'nearest'});
    document.querySelector('#status').textContent=action==='capture' ? poses[person.pose]||'All views captured' : '';
  } else document.querySelector('#status').textContent='';
});
render();
