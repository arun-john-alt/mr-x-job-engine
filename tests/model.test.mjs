import test from 'node:test';
import assert from 'node:assert/strict';
import {isFresh,visibleJobs,loadSaved,reliability,groupJobs,availabilityNotice,postedLabel,newSinceLastVisit,loadPassed,triageProgress,decide,staleness,typicalInterval,cadence} from '../site/model.js';
const now = new Date('2026-12-07T10:00:00Z');
const role = {id:'a',company:'Employer',title:'Growth Marketing Manager',location:'Bangalore, India',lastConfirmedOpenAt:'2026-12-07T09:00:00Z',fit:{total:75,supported:['Paid acquisition']}};
const filters = {query:'',location:'all',minimum:0,savedOnly:false};

test('48-hour boundary hides stale and future confirmations',()=>{
  assert.equal(isFresh({...role,lastConfirmedOpenAt:'2026-12-05T10:00:00Z'},now),false);
  assert.equal(isFresh({...role,lastConfirmedOpenAt:'2026-12-05T10:00:01Z'},now),true);
  assert.equal(isFresh({...role,lastConfirmedOpenAt:'2026-12-07T10:00:01Z'},now),false);
});
test('Bengaluru includes Bangalore without widening to other cities',()=>{
  assert.equal(visibleJobs([role],{...filters,location:'bengaluru'},{},now).length,1);
  assert.equal(visibleJobs([{...role,location:'Mumbai'}],{...filters,location:'bengaluru'},{},now).length,0);
});
test('saved filter and search combine without surfacing expired roles',()=>{
  assert.equal(visibleJobs([role],{...filters,savedOnly:true,query:'  PAID  '},{a:true},now).length,1);
  assert.equal(visibleJobs([role],{...filters,savedOnly:true},{},now).length,0);
  assert.equal(visibleJobs([role],{...filters,minimum:80},{},now).length,0);
});
test('malformed and disabled storage do not prevent browsing',()=>{
  assert.deepEqual(loadSaved({getItem(){return '{broken';}}),{});
  assert.deepEqual(loadSaved({getItem(){throw new Error('blocked');}}),{});
  assert.deepEqual(loadSaved({getItem(){return '[]';}}),{});
});
test('multiple observations in one IST day cannot fake seven-day reliability',()=>{
  const observations=Array.from({length:10},()=>({checkedAt:now.toISOString()}));
  assert.deepEqual(reliability(observations,now),{days:1,required:7});
});


test('primary and international results stay separate, including saved roles',()=>{
  const foreign={...role,id:'b',lane:'international',location:'Global (remote)'};
  assert.deepEqual(visibleJobs([role,foreign],{...filters,lane:'primary'},{},now).map(job=>job.id),['a']);
  assert.deepEqual(visibleJobs([role,foreign],{...filters,lane:'international'},{},now).map(job=>job.id),['b']);
  assert.equal(visibleJobs([role,foreign],{...filters,savedOnly:true},{a:true,b:true},now).length,2);
});

test('company groups preserve every filtered role and rank by the best match',()=>{
  const jobs=[{...role,id:'b',company:'Sarvam',fit:{...role.fit,total:52}},{...role,id:'c',company:'Sarvam',fit:{...role.fit,total:82}},role];
  const groups=groupJobs(jobs);
  assert.deepEqual(groups.map(group=>group.company),['Sarvam','Employer']);
  assert.deepEqual(groups[0].jobs.map(job=>job.id),['c','b']);
  assert.equal(new Set(groups.flatMap(group=>group.jobs.map(job=>job.id))).size,3);
  assert.equal(jobs[0].id,'b');
  const filtered=visibleJobs(jobs,{...filters,minimum:80},{},now);
  assert.deepEqual(groupJobs(filtered).map(group=>group.jobs.length),[1]);
});

test('retained and currently missing evidence stays visibly uncertain without declaring closure',()=>{
  assert.equal(availabilityNotice({...role,refreshState:'Exact employer application evidence checked'}),'');
  assert.match(availabilityNotice({...role,refreshState:'Not returned in this scan; closure unconfirmed'}),/Availability needs confirmation/);
  assert.match(availabilityNotice(role,true),/Missing from the current employer feed/);
});

test('newest sort orders by posting date, keeps undated roles last and groups follow it',()=>{
  const jobs=[{...role,id:'old',company:'A',publishedAt:'2026-10-01',fit:{...role.fit,total:90}},{...role,id:'new',company:'B',publishedAt:'2026-12-06',fit:{...role.fit,total:40}},{...role,id:'undated',company:'C',publishedAt:'',fit:{...role.fit,total:99}}];
  assert.deepEqual(visibleJobs(jobs,{...filters,sort:'newest'},{},now).map(job=>job.id),['new','old','undated']);
  assert.deepEqual(visibleJobs(jobs,{...filters,sort:'match'},{},now).map(job=>job.id),['undated','old','new']);
  assert.deepEqual(groupJobs(jobs,'newest').map(group=>group.company),['B','A','C']);
});

test('posting age is stated plainly and old postings are flagged',()=>{
  const at=new Date('2026-12-07T10:00:00Z');
  assert.equal(postedLabel({publishedAt:'2026-12-07'},at),'Posted today');
  assert.equal(postedLabel({publishedAt:'2026-12-04'},at),'Posted 3 days ago');
  assert.match(postedLabel({publishedAt:'2025-08-04'},at),/months ago; confirm/);
  assert.equal(postedLabel({publishedAt:''},at),'Posting date not published');
  assert.equal(postedLabel({},at),'Posting date not published');
});

test('new-since-last-visit marks nothing on a first visit and survives storage failure',()=>{
  const memory=new Map();
  const storage={getItem:key=>memory.get(key)??null,setItem:(key,value)=>memory.set(key,value)};
  assert.equal(newSinceLastVisit(storage,['a','b']).size,0);
  assert.deepEqual([...newSinceLastVisit(storage,['a','b','c'])],['c']);
  assert.equal(newSinceLastVisit(storage,['a','b','c']).size,0);
  const broken={getItem(){throw new Error('blocked');},setItem(){throw new Error('blocked');}};
  assert.equal(newSinceLastVisit(broken,['a']).size,0);
  assert.equal(newSinceLastVisit(null,['a']).size,0);
});

test('passed roles leave Discover, can be shown again, and never hide saved ones',()=>{
  const other={...role,id:'b'};
  assert.deepEqual(visibleJobs([role,other],{...filters,passed:{a:'x'}},{},now).map(j=>j.id),['b']);
  assert.equal(visibleJobs([role,other],{...filters,passed:{a:'x'},showPassed:true},{},now).length,2);
  assert.equal(visibleJobs([role,other],{...filters,savedOnly:true,passed:{a:'x'}},{a:true},now).length,1);
});

test('triage progress counts every fresh role in the lane and a decision replaces the previous one',()=>{
  const jobs=[role,{...role,id:'b'},{...role,id:'c'},{...role,id:'g',lane:'international'},{...role,id:'old',lastConfirmedOpenAt:'2026-12-01T00:00:00Z'}];
  let state=decide({},{},'a','save');
  state=decide(state.saved,state.passed,'b','pass');
  assert.deepEqual(triageProgress(jobs,'primary',state.saved,state.passed,now),{total:3,kept:1,skipped:1,reviewed:2,done:false});
  state=decide(state.saved,state.passed,'a','pass');
  assert.equal(state.saved.a,undefined);
  state=decide(state.saved,state.passed,'c','save');
  assert.equal(triageProgress(jobs,'primary',state.saved,state.passed,now).done,true);
  state=decide(state.saved,state.passed,'c','clear');
  assert.equal(triageProgress(jobs,'primary',state.saved,state.passed,now).reviewed,2);
  assert.equal(triageProgress([],'primary',{},{},now).done,false);
  assert.deepEqual(loadPassed(null),{});
  assert.deepEqual(loadPassed({getItem(){throw new Error('blocked');}}),{});
});

import {sourceState, ago, readSnapshot, writeSnapshot, STATUSES, loadTracker, track, untrack, syncTracker, unlisted, statusCounts, setStatus, setNote, copyList, parseRoute, routeHash, pageTitle} from '../site/model.js';
import {drawable, recoverSaved, safeUrl} from '../site/model.js';
const memory = (initial = {}) => {const data = new Map(Object.entries(initial)); return {getItem:key => data.has(key) ? data.get(key) : null, setItem:(key, value) => {data.set(key, String(value));}, removeItem:key => {data.delete(key);}};};
const listedRole = {...role, url:'https://jobs.ashbyhq.com/employer/1', lane:'primary'};

const drawn = {...listedRole,fit:{total:75,supported:['Paid acquisition'],gaps:[],categories:[{name:'Location',weight:10,points:10}]}};
test('a kept copy that the page could not draw is refused',()=>{
  const good = {candidate:'mr.x',checkedAt:now.toISOString(),profile:{locations:[],responsibilities:{},tools:{}},sources:[{company:'Employer',status:'Complete'}],jobs:[drawn]};
  assert.equal(drawable(good),true);
  const {fit,...unscored} = drawn;
  for (const bad of [{...good,jobs:[null]},{...good,jobs:[unscored]},{...good,jobs:[{id:'x',lastConfirmedOpenAt:now.toISOString()}]},{...good,sources:[null]},{...good,jobs:[{...drawn,fit:{...drawn.fit,categories:[null]}}]},{...good,checkedAt:'soon'},{...good,candidate:'someone'},null,[]]) {
    assert.equal(drawable(bad),false);
    assert.equal(readSnapshot(memory({'mr.x.snapshot':JSON.stringify({v:1,research:bad,logos:{}})})),null);
  }
});
test('an unreadable saved list is rebuilt from the records instead of being taken as empty',()=>{
  const tracker = setNote(setStatus(track({},listedRole,now),'a','Offer'),'a','important');
  for (const broken of ['{bad','[1]','null','7']) {
    const saved = recoverSaved(memory({'mr.x.saved':broken}),tracker);
    assert.deepEqual(saved,{a:true});
    assert.deepEqual(syncTracker(tracker,saved,[],now),tracker);
  }
  assert.deepEqual(recoverSaved(memory({'mr.x.saved':'{"b":true}'}),tracker),{b:true});
  // A missing list with records still here lost its key, not its roles.
  assert.deepEqual(recoverSaved(memory(),tracker),{a:true});
  assert.deepEqual(recoverSaved(memory(),{}),{});
  assert.deepEqual(recoverSaved({getItem(){throw new Error('blocked');}},tracker),{});
});
test('only a feed read to the end counts as read; a queued feed is neither read nor failed',()=>{
  assert.equal(sourceState('Complete'),'read');
  assert.equal(sourceState('Search complete'),'read');
  assert.equal(sourceState('Queued; not read yet'),'waiting');
  assert.equal(sourceState('Deferred to the next scan; absence is not closure'),'failed');
  assert.equal(sourceState('Rate limited; absence is not closure'),'failed');
  assert.equal(sourceState('Partial career search; absence is not closure'),'failed');
  assert.equal(sourceState('HTTP 500'),'failed');
  assert.equal(sourceState(undefined),'failed');
});
test('last-read times are short and never invented',()=>{
  assert.equal(ago('2026-12-07T09:59:40Z',now),'just now');
  assert.equal(ago('2026-12-07T09:48:00Z',now),'12m ago');
  assert.equal(ago('2026-12-07T08:00:00Z',now),'2h ago');
  assert.equal(ago('2026-12-04T09:00:00Z',now),'3d ago');
  assert.equal(ago(null,now),'');
  assert.equal(ago('nonsense',now),'');
  assert.equal(ago('2026-12-08T09:00:00Z',now),'');
});
test('the snapshot round-trips, refuses foreign or oversized payloads and survives blocked storage',()=>{
  const storage = memory();
  const research = {candidate:'mr.x',checkedAt:now.toISOString(),jobs:[drawn],sources:[{company:'Employer',status:'Complete'}],profile:{name:'mr.x',locations:[],responsibilities:{},tools:{}}};
  assert.equal(writeSnapshot(storage,research,{Employer:'employer.png'}),true);
  assert.deepEqual(readSnapshot(storage),{research,logos:{Employer:'employer.png'}});
  assert.equal(writeSnapshot(storage,research,{},10),false);
  assert.equal(readSnapshot(storage),null);
  assert.equal(readSnapshot(memory({'mr.x.snapshot':JSON.stringify({v:1,research:{...research,candidate:'someone'}})})),null);
  assert.equal(readSnapshot(memory({'mr.x.snapshot':'{broken'})),null);
  assert.equal(readSnapshot({getItem(){throw new Error('blocked');}}),null);
  assert.equal(writeSnapshot({setItem(){throw new Error('full');}},research),false);
});
test('saving creates a record and saving again keeps its status, note and date',()=>{
  const first = track({},listedRole,now);
  assert.deepEqual(first.a,{savedAt:now.toISOString(),status:'Saved',note:'',lastSeenAt:listedRole.lastConfirmedOpenAt,snapshot:{title:listedRole.title,company:'Employer',location:'Bangalore, India',url:'https://jobs.ashbyhq.com/employer/1',fit:75,lane:'primary'}});
  const edited = setNote(setStatus(first,'a','Applied'),'a','  called \n Tuesday ');
  assert.equal(edited.a.status,'Applied'); assert.equal(edited.a.note,'called Tuesday');
  assert.equal(setStatus(edited,'a','Hired'),edited);
  assert.equal(setStatus(edited,'zz','Applied'),edited);
  const again = track(edited,{...listedRole,title:'Renamed'},new Date('2026-12-08T10:00:00Z'));
  assert.equal(again.a.status,'Applied'); assert.equal(again.a.savedAt,now.toISOString()); assert.equal(again.a.snapshot.title,'Renamed');
  assert.deepEqual(untrack(again,'a'),{});
});
test('existing saved ids gain records and a role that leaves the feed stays on the shortlist',()=>{
  const migrated = syncTracker({},{a:true,gone:true},[listedRole],now);
  assert.deepEqual(Object.keys(migrated),['a']);
  const later = new Date('2026-12-10T10:00:00Z');
  const kept = syncTracker(setStatus(migrated,'a','Interviewing'),{a:true},[listedRole],later);
  assert.equal(kept.a.status,'Interviewing');
  assert.equal(kept.a.lastSeenAt,listedRole.lastConfirmedOpenAt);
  assert.deepEqual(unlisted(kept,[listedRole],later).map(item => item.id),['a']);
  assert.deepEqual(unlisted(kept,[],now).map(item => item.id),['a']);
  assert.deepEqual(unlisted(kept,[listedRole],now),[]);
  assert.deepEqual(syncTracker(kept,{},[listedRole],now),{});
  // Saved before records existed and already past 48 hours: it still gains a record, and lands under "No longer listed".
  const stale = syncTracker({},{a:true},[listedRole],later);
  assert.equal(stale.a.snapshot.title,listedRole.title);
  assert.deepEqual(unlisted(stale,[listedRole],later).map(item => item.id),['a']);
  // A stale copy never overwrites what an existing record remembers.
  assert.equal(syncTracker(kept,{a:true},[{...listedRole,title:'Changed'}],later).a.snapshot.title,listedRole.title);
});
test('tracker records from storage are validated, and a damaged one is dropped',()=>{
  const stored = {good:{savedAt:now.toISOString(),status:'Offer',note:'x',lastSeenAt:'bad',snapshot:{title:'T',company:'C',location:'L',url:'javascript:alert(1)',fit:'61',lane:'elsewhere'}},bad:{status:'Saved'},worse:'text'};
  const tracker = loadTracker(memory({'mr.x.tracker':JSON.stringify(stored)}));
  assert.deepEqual(Object.keys(tracker),['good']);
  assert.deepEqual(tracker.good,{savedAt:now.toISOString(),status:'Offer',note:'x',lastSeenAt:null,snapshot:{title:'T',company:'C',location:'L',url:'',fit:61,lane:'primary'}});
  assert.deepEqual(loadTracker(memory({'mr.x.tracker':'[1]'})),{});
  assert.deepEqual(loadTracker({getItem(){throw new Error('blocked');}}),{});
});
test('status counts cover all five states and the copied list is plain text',()=>{
  let tracker = track(track({},listedRole,now),{...listedRole,id:'b',title:'Head of Growth',company:'Other',url:'https://jobs.lever.co/other/2'},now);
  tracker = setStatus(tracker,'b','Applied');
  assert.deepEqual(statusCounts(tracker),{Saved:1,Applied:1,Interviewing:0,Offer:0,Closed:0});
  assert.equal(STATUSES.length,5);
  assert.equal(copyList(tracker,['b','a','missing']),'Head of Growth · Other · Applied · https://jobs.lever.co/other/2\nGrowth Marketing Manager · Employer · Saved · https://jobs.ashbyhq.com/employer/1');
});
test('routes parse and print both ways, and anything else is left alone',()=>{
  for (const view of ['jobs','international','saved','profile','sources']) assert.deepEqual(parseRoute(routeHash(view)),{view});
  assert.equal(routeHash('jobs'),'#/'); assert.equal(routeHash('international'),'#/global');
  assert.deepEqual(parseRoute(routeHash('saved','ab12')),{role:'ab12'});
  assert.equal(parseRoute('#/role/%E0%A4%A'),null);
  assert.equal(parseRoute('#main'),null); assert.equal(parseRoute(''),null); assert.equal(parseRoute('#/nowhere'),null); assert.equal(parseRoute('#/role/'),null); assert.equal(parseRoute('#/saved/extra'),null);
  assert.equal(pageTitle('saved'),'mr.x · Saved');
  assert.equal(pageTitle('jobs',listedRole),'mr.x · Growth Marketing Manager at Employer');
});
test('a day-only date shows the day and never a clock time or a time zone',async()=>{
  const {stampLabel,dayOnly} = await import('../site/model.js');
  const at = new Date('2026-12-30T10:00:00Z');
  const day = stampLabel('2026-12-24',at);
  assert.match(day,/24/); assert.match(day,/Dec/);
  assert.doesNotMatch(day,/\d:\d\d|IST|2026/);
  // Once the year turns, the day alone would be ambiguous.
  assert.match(stampLabel('2026-12-24',new Date('2027-01-02T00:00:00Z')),/24.*Dec.*2026/);
  const timed = stampLabel('2026-12-30T06:19:51Z',at);
  assert.match(timed,/30/); assert.match(timed,/\d:\d\d/); assert.match(timed,/ IST$/);
  assert.match(stampLabel(Date.parse('2026-12-30T06:19:51Z'),at),/\d:\d\d.* IST$/);
  assert.equal(stampLabel('2026-02-31',at),'2026-02-31');
  assert.equal(dayOnly('2026-12-24'),true); assert.equal(dayOnly('2026-12-24T00:00:00Z'),false); assert.equal(dayOnly(undefined),false);
});
test('news is shown for its window, counted from today, and then left out',async()=>{
  const {recentNews} = await import('../site/model.js');
  const at = new Date('2026-12-30T10:00:00Z');
  const news = [{date:'2026-12-10'},{date:'2026-10-01'},{date:'2026-09-30'},{date:'2026-07'},{date:'soon'},{},{date:'2026-02-31'}];
  // 1 October is 90 days back and stays; 30 September is 91 and goes, as does anything without a full date.
  assert.deepEqual(recentNews(news,90,at).map(item=>item.date),['2026-12-10','2026-10-01']);
  assert.deepEqual(recentNews(news,undefined,at).map(item=>item.date),['2026-12-10','2026-10-01']);
  assert.deepEqual(recentNews(news,30,at).map(item=>item.date),['2026-12-10']);
  assert.deepEqual(recentNews(news,90,new Date('2026-12-31T00:00:00Z')).map(item=>item.date),['2026-12-10']);
  assert.deepEqual(recentNews(undefined,90,at),[]);
});

test('the page knows how old the employer check is: current, late from 12 hours, expired from 48',()=>{
  const checked='2026-12-30T10:10:59Z',at=hours=>staleness(checked,new Date(Date.parse(checked)+hours*3600000));
  assert.deepEqual(at(0.05),{level:'current',label:'3m ago'});
  assert.deepEqual(at(5),{level:'current',label:'5h ago'});
  assert.equal(at(11.9).level,'current');
  assert.deepEqual(at(12),{level:'late',label:'12h ago'});
  assert.equal(at(47.9).level,'late');
  assert.deepEqual(at(48),{level:'expired',label:'2d ago'});
  assert.deepEqual(at(-0.1),{level:'unknown',label:''});
  assert.deepEqual(staleness('nonsense'),{level:'unknown',label:''});
  assert.deepEqual(staleness(undefined),{level:'unknown',label:''});
});

test('how often employers are checked is worked out from the recorded checks, never claimed',()=>{
  const now=new Date('2026-12-30T12:00:00Z'),every=(hours,count)=>Array.from({length:count},(_,index)=>({checkedAt:new Date(now-index*hours*3600000).toISOString()}));
  assert.equal(typicalInterval(every(4,12),now),4);
  assert.equal(cadence(every(4,12),now),'about every 4 hours');
  assert.equal(cadence(every(0.9,12),now),'about every hour');
  // One long outage does not change what is typical; checks older than a week do not count.
  assert.equal(typicalInterval([...every(4,12),{checkedAt:'2026-12-20T00:00:00Z'},{checkedAt:'nonsense'},null],now),4);
  for (const few of [every(4,5),[],undefined,null]) {assert.equal(typicalInterval(few,now),null);assert.equal(cadence(few,now),'several times a day');}
});

test('a role that stays listed is never new again, however many ids are remembered',()=>{
  const values={'mr.x.seen':JSON.stringify(Array.from({length:2000},(_,index)=>`old-${index}`))};
  const storage={getItem:key=>values[key]??null,setItem:(key,value)=>{values[key]=value;}};
  const listed=['old-0','old-1','old-2'];
  assert.deepEqual([...newSinceLastVisit(storage,[...listed,'fresh-1'])],['fresh-1']);
  assert.deepEqual([...newSinceLastVisit(storage,[...listed,'fresh-1'])],[]);
  assert.equal(JSON.parse(values['mr.x.seen']).length,2000);
});

test('a payload is refused when its weights are not numbers or its profile lacks the lists the page draws',()=>{
  const job={id:'a',title:'T',company:'C',location:'L',url:'https://example.com/',fit:{total:50,supported:[],gaps:[],categories:[{name:'Tools',weight:15,points:3,evidence:''}]}};
  const payload={candidate:'mr.x',checkedAt:'2026-12-30T00:00:00Z',profile:{locations:[],responsibilities:{},tools:{}},jobs:[job],sources:[]};
  const weigh=change=>({...payload,jobs:[{...job,fit:{...job.fit,categories:[{...job.fit.categories[0],...change}]}}]});
  assert.equal(drawable(payload),true);
  for (const change of [{weight:'"/><img src=x>'},{points:'3'},{weight:undefined},{points:NaN}]) assert.equal(drawable(weigh(change)),false);
  for (const field of ['locations','responsibilities','tools']) assert.equal(drawable({...payload,profile:{...payload.profile,[field]:undefined}}),false);
});

test('only an https address without credentials becomes a link',()=>{
  assert.equal(safeUrl('https://jobs.ashbyhq.com/x'),'https://jobs.ashbyhq.com/x');
  for (const value of ['javascript:alert(1)','data:text/html,x','http://example.com/','https://user:pass@example.com/','',null]) assert.equal(safeUrl(value),'');
});
