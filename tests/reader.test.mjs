import test from 'node:test';
import assert from 'node:assert/strict';
import {sourceEndpoint,listingFromBlob,loadListing,safeDescription,clearReaderCache,ListingUnavailableError} from '../site/reader.js';
const job={url:'https://jobs.ashbyhq.com/example/role-one',sourceUrl:'https://api.ashbyhq.com/posting-api/job-board/example'};
const blob={jobs:[{jobUrl:job.url,isListed:true,title:'Marketing Manager',descriptionHtml:'<h2>Responsibilities</h2><ul><li>Own campaign measurement.</li></ul>',employmentType:'FullTime',location:'Worldwide',workplaceType:'Remote'}]};
test('reader permits only exact public employer API routes',()=>{
  assert.equal(sourceEndpoint(job.sourceUrl),job.sourceUrl);
  assert.equal(sourceEndpoint(job.sourceUrl+'?includeCompensation=true'),job.sourceUrl+'?includeCompensation=true');
  assert.throws(()=>sourceEndpoint(job.sourceUrl+'?includeCompensation=true&token=private'));
  for(const url of ['https://api.ashbyhq.com.evil.example/posting-api/job-board/example','http://api.ashbyhq.com/posting-api/job-board/example','https://user:secret@api.ashbyhq.com/posting-api/job-board/example','https://api.ashbyhq.com/private','https://api.ashbyhq.com/posting-api/job-board/example?token=private']) assert.throws(()=>sourceEndpoint(url));
});
test('complete description and published terms remain intact',()=>{
  const content=listingFromBlob(job,blob);
  assert.match(content.html,/Responsibilities/);
  assert.ok(content.facts.some(([name,value])=>name==='Employment'&&value==='Full time'));
  assert.throws(()=>listingFromBlob(job,{jobs:[]}),ListingUnavailableError);
  assert.throws(()=>listingFromBlob(job,{jobs:[{...blob.jobs[0],isListed:false}]}));
});
test('reader verifies exact Greenhouse and Lever posting identity',()=>{
  const green={url:'https://job-boards.greenhouse.io/example/jobs/123',sourceUrl:'https://boards-api.greenhouse.io/v1/boards/example/jobs/123'};
  assert.match(listingFromBlob(green,{absolute_url:green.url,content:'Full employer content'}).html,/Full employer/);
  assert.throws(()=>listingFromBlob(green,{absolute_url:green.url+'4',content:'Different role'}));
  const lever={url:'https://jobs.lever.co/example/123',sourceUrl:'https://api.lever.co/v0/postings/example/123'};
  const content=listingFromBlob(lever,{hostedUrl:lever.url,description:'Overview',lists:[{text:'Requirements',content:'<ul><li>Campaign experience</li></ul>'}],additional:'Benefits'});
  assert.match(content.html,/Requirements.*Campaign experience.*Benefits/);
});
test('public requests omit credentials and cache a board without sending candidate facts',async()=>{
  clearReaderCache();let calls=0;
  const fetcher=async(url,options)=>{calls++;assert.equal(url,job.sourceUrl);assert.equal(options.credentials,'omit');assert.equal(options.referrerPolicy,'no-referrer');assert.equal(options.body,undefined);return {ok:true,text:async()=>JSON.stringify(blob)};};
  await Promise.all([loadListing(job,fetcher),loadListing(job,fetcher)]);
  assert.equal(calls,1);
});
test('failed requests can retry without discarding verified research',async()=>{
  clearReaderCache();await assert.rejects(loadListing(job,async()=>({ok:false})));
  const content=await loadListing(job,async()=>({ok:true,text:async()=>JSON.stringify(blob)}));
  assert.ok(content.html);
});

test('custom employer career links retain exact Greenhouse vacancy identity',()=>{
  const green={url:'https://job-boards.greenhouse.io/databricks/jobs/123',sourceUrl:'https://boards-api.greenhouse.io/v1/boards/databricks/jobs/123'};
  assert.equal(listingFromBlob(green,{absolute_url:'https://databricks.com/company/careers/open-positions/job?gh_jid=123',content:'Full employer description'}).html,'Full employer description');
  assert.throws(()=>listingFromBlob(green,{absolute_url:'https://databricks.com/company/careers/open-positions/job?gh_jid=124',content:'Wrong role'}));
  assert.throws(()=>listingFromBlob(green,{absolute_url:'https://databricks.com.evil.example/job?gh_jid=123',content:'Wrong host'}));
});

const kulaUrl='https://careers.kula.ai/example/123-marketing-manager';
const captured=()=>({id:'role-kula',url:kulaUrl,sourceUrl:kulaUrl,capturedDescription:true,lastConfirmedOpenAt:new Date().toISOString()});
const workday=()=>({id:'role-workday',url:'https://example.wd5.myworkdayjobs.com/en-US/Careers/job/Chennai/Marketing-Manager_R-123',sourceUrl:'https://example.wd5.myworkdayjobs.com/wday/cxs/example/Careers/jobs',capturedDescription:true,lastConfirmedOpenAt:new Date().toISOString()});
const store={schemaVersion:1,checkedAt:'2026-12-22T12:57:07+00:00',descriptions:{'role-kula':{html:'<p>Full employer description</p>',plain:'Full employer description',facts:[['Location','Chennai'],['Employment','']]},'role-workday':{html:'<p>Workday text</p>',plain:'Workday text',facts:[['Location','Bengaluru']]}}};
const storeFetcher=(payload=store,seen=[])=>async(url,options)=>{seen.push([url,options]);return {ok:true,text:async()=>typeof payload==='string'?payload:JSON.stringify(payload)};};

test('captured descriptions come from one cached same-site file and need fresh, matching evidence',async()=>{
  clearReaderCache();const seen=[];const fetcher=storeFetcher(store,seen);
  const [first,second]=await Promise.all([loadListing(captured(),fetcher),loadListing(captured(),fetcher)]);
  assert.deepEqual(first,{html:'<p>Full employer description</p>',plain:'Full employer description',facts:[['Location','Chennai']],captured:true});
  assert.deepEqual(second,first);
  assert.equal((await loadListing(workday(),fetcher)).html,'<p>Workday text</p>');
  assert.equal(seen.length,1);
  assert.match(seen[0][0],/^data\/descriptions\.json\?refresh=\d+$/);
  assert.equal(seen[0][1].credentials,'omit');assert.equal(seen[0][1].cache,'no-store');assert.equal(seen[0][1].body,undefined);
  await assert.rejects(loadListing({...captured(),lastConfirmedOpenAt:'2020-01-01T00:00:00Z'},fetcher),/fresh check/);
  await assert.rejects(loadListing({...captured(),sourceUrl:'https://evil.example/123'},fetcher),/Unapproved/);
  await assert.rejects(loadListing({...captured(),url:'https://evil.example/123',sourceUrl:'https://evil.example/123'},fetcher),/Unapproved/);
  assert.equal(seen.length,1);
  clearReaderCache();await loadListing(captured(),fetcher);
  assert.equal(seen.length,2);
});

test('a role without a captured entry is unavailable, and prototype names are not entries',async()=>{
  clearReaderCache();const fetcher=storeFetcher();
  await assert.rejects(loadListing({...captured(),id:'role-absent'},fetcher),ListingUnavailableError);
  await assert.rejects(loadListing({...captured(),id:'constructor'},fetcher),ListingUnavailableError);
  await assert.rejects(loadListing({...captured(),id:undefined},fetcher),ListingUnavailableError);
});

test('a malformed or failed descriptions file is an ordinary failure that can be retried',async()=>{
  for(const payload of ['not json',{schemaVersion:2,descriptions:store.descriptions},{schemaVersion:1,descriptions:[]},{schemaVersion:1},{schemaVersion:1,descriptions:{'role-kula':{html:'<p>x</p>',plain:'x',facts:[['Location']]}}},{schemaVersion:1,descriptions:{'role-kula':{html:'',plain:'',facts:[]}}},{schemaVersion:1,descriptions:{'role-kula':{html:7,plain:'x',facts:[]}}},{schemaVersion:1,descriptions:{'role-kula':null}}]) {
    clearReaderCache();
    await assert.rejects(loadListing(captured(),storeFetcher(payload)),error=>!(error instanceof ListingUnavailableError));
  }
  clearReaderCache();
  await assert.rejects(loadListing(captured(),async()=>({ok:false})),error=>!(error instanceof ListingUnavailableError));
  assert.equal((await loadListing(captured(),storeFetcher())).plain,'Full employer description');
});

test('Workday postings always use captured text and only on a genuine Workday host',async()=>{
  clearReaderCache();const seen=[];const fetcher=storeFetcher(store,seen);
  assert.equal((await loadListing(workday(),fetcher)).facts[0][1],'Bengaluru');
  await assert.rejects(loadListing({...workday(),capturedDescription:undefined},fetcher),error=>!(error instanceof ListingUnavailableError)&&/captured/.test(error.message));
  await assert.rejects(loadListing({...workday(),id:'role-absent'},fetcher),ListingUnavailableError);
  const good=workday();
  for(const change of [{url:good.url.replace('https:','http:')},{url:good.url.replace('myworkdayjobs.com','myworkdayjobs.com.evil.example')},{url:good.url.replace('example.wd5','example')},{url:good.url.replace('example.wd5','user:secret@example.wd5')},{url:good.url.replace('.com/','.com:8443/')},{sourceUrl:good.sourceUrl.replace('example.wd5','other.wd5')},{sourceUrl:good.sourceUrl.replace('/wday/cxs/','/private/')},{sourceUrl:'https://evil.example/wday/cxs/example/Careers/jobs'},{sourceUrl:undefined}]) await assert.rejects(loadListing({...good,...change},fetcher),/Unapproved|Invalid URL/);
  assert.equal(seen.length,1);
});

test('an inline description on the role is no longer trusted',async()=>{
  clearReaderCache();
  const old={url:kulaUrl,sourceUrl:kulaUrl,lastConfirmedOpenAt:new Date().toISOString(),employerDescription:{html:'<p>Inline</p>',plain:'Inline',facts:[]}};
  await assert.rejects(loadListing(old,()=>{throw new Error('Nothing should be requested');}),/Unapproved/);
});

test('Greenhouse postings on the EU board host keep their exact identity',()=>{
  const green={url:'https://job-boards.eu.greenhouse.io/example/jobs/123',sourceUrl:'https://boards-api.greenhouse.io/v1/boards/example/jobs/123'};
  assert.equal(listingFromBlob(green,{absolute_url:green.url,content:'EU content'}).html,'EU content');
  assert.equal(listingFromBlob(green,{absolute_url:'https://job-boards.greenhouse.io/example/jobs/123',content:'Same vacancy'}).html,'Same vacancy');
  assert.throws(()=>listingFromBlob(green,{absolute_url:'https://job-boards.eu.greenhouse.io/example/jobs/124',content:'Wrong role'}));
  assert.throws(()=>listingFromBlob(green,{absolute_url:'https://job-boards.eu.greenhouse.io/other/jobs/123',content:'Wrong board'}));
  assert.throws(()=>listingFromBlob(green,{absolute_url:'https://job-boards.eu.greenhouse.io.evil.example/example/jobs/123',content:'Wrong host'}));
  assert.throws(()=>sourceEndpoint('https://boards-api.eu.greenhouse.io/v1/boards/example/jobs/123'));
});

test('employer HTML keeps its structure and loses every attribute the page would block',()=>{
  const clean=safeDescription('<div class="x"><h2 style="color:red">About</h2><p style="margin:0" onclick="steal()"><span style="font-weight:700">Own</span> <strong>campaigns</strong> and <em>measure</em><br/>them.</p><ul><li>One<li>Two</ul><ol><li><p>Three</p></li></ol></div>');
  assert.equal(clean,'<h4>About</h4><p>Own <strong>campaigns</strong> and <em>measure</em><br>them.</p><ul><li>One</li><li>Two</li></ul><ol><li><p>Three</p></li></ol>');
  assert.doesNotMatch(clean,/style|class|onclick|span|div/);
  assert.equal(safeDescription('<p>One<p>Two<h3>Three</h3>'),'<p>One</p><p>Two</p><h4>Three</h4>');
  assert.equal(safeDescription('<P STYLE="x">Upper</P>'),'<p>Upper</p>');
  // Containers that are dropped still separate their text, without a stray break at either end or beside real blocks.
  assert.equal(safeDescription('<div>First sentence.</div><div>Second sentence.</div><div><span>Third</span></div>'),'First sentence.<br>Second sentence.<br>Third');
  assert.equal(safeDescription('<section>One</section><strong>Two</strong><div><p>Three</p></div><div>Four</div>'),'One<br><strong>Two</strong><p>Three</p>Four');
  assert.equal(safeDescription('<div><div>Nested</div></div><ul><li><div>Item</div></li></ul><div>After</div>'),'Nested<ul><li>Item</li></ul>After');
  assert.equal(safeDescription('<p>Para<div>inside</div>more</p>'),'<p>Para<br>inside<br>more</p>');
  assert.equal(safeDescription('<p><span style="font-size:11pt">Rocketlane is a <u>fast-growing</u> company.</span></p><p>&nbsp;</p><h3><strong>What you will do</strong></h3><ul><li><span style="x">Lead launches</span></li></ul>'),'<p>Rocketlane is a fast-growing company.</p><p>&nbsp;</p><h4><strong>What you will do</strong></h4><ul><li>Lead launches</li></ul>');
  assert.equal(safeDescription('<p>AT&amp;T &nbsp; 3 < 4 > 2</p>'),'<p>AT&amp;T &nbsp; 3 &lt; 4 &gt; 2</p>');
});

test('blocked and unsafe elements are removed together with their content',()=>{
  const dirty='<p>Keep</p><style>p{color:red}</style><script>alert("</p>")</script><SCRIPT SRC="https://evil.example/x.js"></SCRIPT><link rel="stylesheet" href="https://evil.example/x.css"><meta http-equiv="refresh" content="0"><iframe src="https://evil.example"></iframe><object data="x"><p>inside object</p></object><embed src="x"><form action="https://evil.example"><p>inside form</p><input name="a"><textarea>typed</textarea><select><option>pick</option></select><button>Send</button></form><input value="loose"><button>Loose</button><svg onload="steal()"><circle/><svg><a href="https://evil.example">nested</a></svg></svg><math><mi>x</mi></math><video src="https://evil.example/v.mp4">clip</video><img src="https://evil.example/pixel.png" onerror="steal()"><img src="data:image/png;base64,AAAA"><!-- <p>comment</p> --><noscript><p>fallback</p></noscript><p>End</p>';
  assert.equal(safeDescription(dirty),'<p>Keep</p><p>End</p>');
  assert.equal(safeDescription('<p>Before</p><script>never closed <p>After</p>'),'<p>Before</p>');
  assert.equal(safeDescription('<p>Text</p><form><p>never closed'),'<p>Text</p>');
  assert.equal(safeDescription('<p a="><script>alert(1)</script>">Quoted</p>'),'<p>Quoted</p>');
  assert.equal(safeDescription('<p>Broken <script src=x'),'<p>Broken &lt;script src=x</p>');
  assert.equal(safeDescription('<p>İİİ</p><STYLE>p{}</STYLE><p>After İ</p><script>x()</SCRIPT ><p>Last</p>'),'<p>İİİ</p><p>After İ</p><p>Last</p>');
  assert.doesNotMatch(safeDescription('<p>x</p><scr<script>ipt>alert(1)</scr</script>ipt>'),/<script/i);
});

test('links survive only as https links that open in a new tab',()=>{
  const attributes=' target="_blank" rel="noopener noreferrer nofollow" referrerpolicy="no-referrer"';
  assert.equal(safeDescription('<p><a class="c" style="color:red" onclick="steal()" target="_self" href="https://example.com/careers?a=1&amp;b=2">Careers</a></p>'),`<p><a href="https://example.com/careers?a=1&amp;b=2"${attributes}>Careers</a></p>`);
  assert.equal(safeDescription("<a href='https://example.com/a'>single</a> <a href=https://example.com/b>bare</a>"),`<a href="https://example.com/a"${attributes}>single</a> <a href="https://example.com/b"${attributes}>bare</a>`);
  for(const href of ['javascript:alert(1)','JaVaScRiPt:alert(1)',' javascript:alert(1)','java&#x73;cript:alert(1)','jav&#9;ascript:alert(1)','data:text/html,<script>alert(1)</script>','data:text/html;base64,PHNjcmlwdD4=','vbscript:x','http://example.com/','//example.com/','/relative','mailto:a@example.com','https://user:secret@example.com/','']) {
    const clean=safeDescription(`<p><a href="${href}">Label</a></p>`);
    assert.equal(clean,'<p>Label</p>',href);
  }
  assert.equal(safeDescription('<a href="javascript:alert(1)" href="https://example.com/">first wins</a>'),'first wins');
  assert.equal(safeDescription('<a href="https://example.com/&quot;onmouseover=&quot;steal()">x</a>'),`<a href="https://example.com/%22onmouseover=%22steal()"${attributes}>x</a>`);
  assert.equal(safeDescription('<a href="https://a.example/">one<a href="https://b.example/">two</a></a>'),`<a href="https://a.example/"${attributes}>one</a><a href="https://b.example/"${attributes}>two</a>`);
});

test('entity-encoded documents and plain text fall back safely',()=>{
  assert.equal(safeDescription('&lt;p style=&quot;x&quot;&gt;Encoded &amp;amp; whole&lt;/p&gt;&lt;script&gt;alert(1)&lt;/script&gt;'),'<p>Encoded &amp; whole</p>');
  assert.equal(safeDescription('Plain words about &lt;p&gt; tags <b>here</b>'),'Plain words about &lt;p&gt; tags <b>here</b>');
  assert.equal(safeDescription('','First line\nsecond <b>line</b>\n\nNext'),'<p>First line<br>second &lt;b&gt;line&lt;/b&gt;</p><p>Next</p>');
  assert.equal(safeDescription('<script>only()</script><p>&nbsp;</p>','Readable text'),'<p>Readable text</p>');
  assert.equal(safeDescription(undefined),'<p></p>');
});

test('every captured description on the site is cleaned to the permitted tags',async()=>{
  const {readFile}=await import('node:fs/promises');
  const {descriptions}=JSON.parse(await readFile(new URL('../site/data/descriptions.json',import.meta.url),'utf8'));
  for(const [id,entry] of Object.entries(descriptions)) {
    const clean=safeDescription(entry.html,entry.plain);
    assert.doesNotMatch(clean,/<(?!\/?(?:p|ul|ol|li|strong|b|em|i|br|h4|a|blockquote|table|thead|tbody|tr|th|td|hr)\b)/,id);
    assert.doesNotMatch(clean,/<[a-z0-9]+\s(?!href="https:\/\/[^"]*" target="_blank" rel="noopener noreferrer nofollow" referrerpolicy="no-referrer">)/,id);
    assert.ok(clean.replace(/<[^>]*>/g,'').trim().length>200,id);
  }
});

test('a Greenhouse posting on the employer own careers page is accepted only for the exact board and posting',()=>{
  const role={url:'https://job-boards.greenhouse.io/datadog/jobs/8139190',sourceUrl:'https://boards-api.greenhouse.io/v1/boards/datadog/jobs/8139190'};
  const own='https://careers.datadoghq.com/detail/8139190/?gh_jid=8139190';
  const answer={id:8139190,absolute_url:own,content:'Own page content'};
  assert.equal(listingFromBlob(role,answer).html,'Own page content');
  assert.equal(listingFromBlob(role,{...answer,id:'8139190',absolute_url:'https://www.wiz.io/careers/job/8139190/:title?utm=x&gh_jid=8139190'}).html,'Own page content');
  assert.equal(listingFromBlob({...role,url:'https://job-boards.eu.greenhouse.io/datadog/jobs/8139190'},answer).html,'Own page content');
  for(const change of [{id:8139191},{id:undefined},{id:[8139190]},{absolute_url:own.replace('gh_jid=8139190','gh_jid=8139191')},{absolute_url:own+'&gh_jid=8139190'},{absolute_url:own+'&gh_jid=8139191'},{absolute_url:own.replace('https:','http:')},{absolute_url:own.replace('careers.','user:secret@careers.')},{absolute_url:own.replace('careers.','user@careers.')},{absolute_url:'https://careers.datadoghq.com/detail/8139190/'},{absolute_url:own.replace('gh_jid=8139190','gh_jid=8139190x')},{absolute_url:'/detail/?gh_jid=8139190'},{absolute_url:''}]) assert.throws(()=>listingFromBlob(role,{...answer,...change}),/identity changed|Invalid URL/,JSON.stringify(change));
  for(const change of [{url:'https://job-boards.greenhouse.io/datadog/jobs/8139191'},{url:'https://job-boards.greenhouse.io/other/jobs/8139190'},{url:'http://job-boards.greenhouse.io/datadog/jobs/8139190'},{url:'https://user:secret@job-boards.greenhouse.io/datadog/jobs/8139190'},{url:'https://job-boards.greenhouse.io.evil.example/datadog/jobs/8139190'},{url:'https://evil.example/datadog/jobs/8139190'},{sourceUrl:'https://boards-api.greenhouse.io/v1/boards/other/jobs/8139190'},{sourceUrl:'https://boards-api.greenhouse.io/v1/boards/datadog/jobs/8139191'}]) assert.throws(()=>listingFromBlob({...role,...change},answer),/identity changed/,JSON.stringify(change));
});
