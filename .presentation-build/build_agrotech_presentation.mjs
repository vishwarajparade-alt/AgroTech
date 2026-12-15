import fs from 'node:fs/promises'
import path from 'node:path'
import { Presentation, PresentationFile } from '@oai/artifact-tool'

const workspace = '/Users/vishwaraj/AgroTech Ai'
const buildDir = path.join(workspace, '.presentation-build')
const outputDir = path.join(workspace, 'output')
const candidate = path.join(buildDir, 'AgroTech_AI_EDI_Project_Presentation.candidate.pptx')
const finalFile = path.join(outputDir, 'AgroTech_AI_EDI_Project_Presentation.pptx')

const C = { ink: '#182A3A', green: '#1B7652', forest: '#0E4937', mint: '#DDEFE6', cream: '#F8F6EF', gold: '#E5B649', line: '#D9E2DB', muted: '#5E6E69', red: '#B65A4C', white: '#FFFFFF' }
const page = { w: 1280, h: 720, left: 72, right: 1208 }

async function bytes(file) { const b = await fs.readFile(file); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) }
function rect(slide, x, y, w, h, fill, radius = 0, line = 'none') {
  return slide.shapes.add({ geometry: radius ? 'roundRect' : 'rect', position: { left: x, top: y, width: w, height: h }, fill, line: { style: 'solid', fill: line, width: line === 'none' ? 0 : 1 } })
}
function text(slide, value, x, y, w, h, { size = '18pt', color = C.ink, bold = false, align = 'left', italic = false } = {}) {
  const shape = slide.shapes.add({ name: 'text', geometry: 'textbox', position: { left: x, top: y, width: w, height: h }, fill: 'none', line: { style: 'solid', fill: 'none', width: 0 } })
  shape.text = value
  shape.text.style = { fontSize: size, fontFamily: 'Arial', color, bold, italic, textAlign: align, marginLeft: 0, marginRight: 0, marginTop: 0, marginBottom: 0 }
  return shape
}
function title(slide, heading, sub = '') {
  text(slide, heading, 72, 48, 920, 48, { size: '30pt', bold: true })
  if (sub) text(slide, sub, 72, 100, 1000, 28, { size: '14pt', color: C.muted })
  rect(slide, 72, 136, 88, 4, C.gold, 2)
  text(slide, 'AgroTech AI', 1075, 54, 133, 22, { size: '12pt', color: C.green, bold: true, align: 'right' })
}
function footer(slide, n) { text(slide, `EDI Project Presentation  |  ${n}`, 72, 680, 1136, 16, { size: '9pt', color: C.muted, align: 'right' }) }
function bullet(slide, value, x, y, w, color = C.ink) { rect(slide, x, y + 8, 8, 8, C.green, 4); text(slide, value, x + 18, y, w - 18, 42, { size: '16pt', color }) }
function card(slide, x, y, w, h, label, body, accent = C.green) { rect(slide, x, y, w, h, C.white, 18, C.line); rect(slide, x, y, 8, h, accent, 6); text(slide, label, x + 24, y + 22, w - 44, 26, { size: '16pt', bold: true }); text(slide, body, x + 24, y + 57, w - 46, h - 70, { size: '13pt', color: C.muted }) }

async function main() {
  await fs.mkdir(buildDir, { recursive: true }); await fs.mkdir(outputDir, { recursive: true })
  const deck = Presentation.create({ slideSize: { width: 1280, height: 720 } })

  // 1 Cover
  { const s = deck.slides.add(); s.background.fill = C.cream
    rect(s, 0, 0, 570, 720, C.forest); rect(s, 72, 100, 88, 5, C.gold, 3)
    text(s, 'AGROTECH AI', 72, 140, 390, 42, { size: '17pt', color: C.gold, bold: true })
    text(s, 'AI-powered support\nfor smarter farming', 72, 205, 455, 150, { size: '38pt', color: C.white, bold: true })
    text(s, 'EDI Project Presentation', 72, 385, 360, 28, { size: '18pt', color: '#DDEFE6' })
    text(s, 'Crop planning, budget optimization, plant health, weather, and agricultural guidance', 72, 430, 400, 68, { size: '15pt', color: '#DDEFE6' })
    text(s, 'December 2026', 72, 630, 220, 22, { size: '12pt', color: '#DDEFE6', italic: true })
    s.images.add({ blob: await bytes(path.join(workspace, 'frontend web/public/images/farm/maharashtra-field.jpg')), contentType: 'image/jpeg', alt: 'Cultivated field in Maharashtra', fit: 'cover', position: { left: 570, top: 0, width: 710, height: 720 } })
    rect(s, 570, 0, 710, 720, '#102D2390')
    text(s, 'From farm data to clear decisions', 640, 565, 520, 44, { size: '25pt', color: C.white, bold: true, align: 'right' })
  }
  // 2 Problem
  { const s = deck.slides.add(); s.background.fill = C.cream; title(s, 'Farm decisions use scattered information', 'Farmers need one place to connect field conditions, crop choices, costs, and guidance')
    card(s, 72, 188, 335, 208, 'Crop choice', 'Crop suitability changes with soil, water availability, season, and local weather.', C.green)
    card(s, 472, 188, 335, 208, 'Cost planning', 'Farmers need to compare crop-wise land allocation with their whole-farm budget.', C.gold)
    card(s, 872, 188, 335, 208, 'Timely support', 'Questions about weather, diseases, market data, and crop care need clear answers.', C.red)
    text(s, 'AgroTech AI brings these decision points into a single farmer-focused workspace.', 150, 485, 980, 40, { size: '22pt', bold: true, color: C.forest, align: 'center' }); footer(s, 2)
  }
  // 3 Solution
  { const s = deck.slides.add(); s.background.fill = C.white; title(s, 'AgroTech AI connects key farming tasks', 'A web platform designed for day-to-day agricultural decisions')
    const steps = [['1','Farmer profile','Location, land, soil, water, season'],['2','Farm analysis','Weather and crop suitability'],['3','Plan selection','Final crops and land allocation'],['4','Budget planning','Crop-wise costs and local quotes'],['5','Guidance','Chat, disease, seasonal and market support']]
    steps.forEach(([num, h, b], i) => { const x = 72 + i * 228; rect(s, x, 220, 184, 212, C.cream, 22, C.line); rect(s, x + 20, 240, 38, 38, C.green, 19); text(s, num, x + 20, 248, 38, 22, { size: '15pt', color: C.white, bold: true, align: 'center' }); text(s, h, x + 20, 304, 145, 42, { size: '16pt', bold: true }); text(s, b, x + 20, 358, 145, 52, { size: '12pt', color: C.muted }) }); footer(s, 3)
  }
  // 4 Workflow
  { const s = deck.slides.add(); s.background.fill = C.cream; title(s, 'Farmer choices drive crop recommendations', 'AI alternatives support the decision, while the farmer confirms the final plan')
    const flow = [['Farm details','Location, area, soil, water and season'],['Crops in mind','Search categories or add custom crops'],['AI alternatives','Ranked separately from farmer selections'],['Final crop plan','Allocate land across confirmed crops'],['Budget Optimizer','Load the saved plan with crop-wise budgets']]
    flow.forEach(([h,b], i) => { const x = 72 + i * 228; rect(s,x,215,190,220,C.white,16,C.line); text(s,h,x+18,240,154,42,{size:'16pt',bold:true,color:C.forest}); text(s,b,x+18,305,154,82,{size:'12pt',color:C.muted}); if(i<4) text(s,'›',x+194,300,26,40,{size:'27pt',color:C.gold,bold:true,align:'center'}) });
    text(s, 'Saved crop plan: crop ID, crop name, allocated acres, farm area, season, budget and farmer ID', 150, 520, 980, 34, { size: '17pt', color: C.green, bold: true, align: 'center' }); footer(s, 4)
  }
  // 5 Crop and budget
  { const s = deck.slides.add(); s.background.fill = C.white; title(s, 'One plan for crops and budget', 'Only final farmer-confirmed crops transfer to the budget module')
    s.images.add({ blob: await bytes(path.join(workspace, 'frontend web/public/images/farm/tomato-on-plant.jpg')), contentType: 'image/jpeg', alt: 'Tomato crop', fit: 'cover', position: { left: 72, top: 180, width: 360, height: 390 } })
    rect(s, 72, 180, 360, 390, '#0E493760')
    text(s,'Crop Recommendation',100,430,285,34,{size:'22pt',color:C.white,bold:true}); text(s,'Search crops, select multiple options, and allocate available land.',100,477,285,58,{size:'14pt',color:C.white})
    const rows = [['Rice','3 acres','₹69,780'],['Sorghum (Jowar)','3 acres','₹51,030'],['Maize','3 acres','₹55,869']]
    rect(s, 485, 180, 720, 390, C.cream, 18, C.line); text(s,'Crop-wise budget view',515,208,250,28,{size:'18pt',bold:true});
    ;['Selected crop','Land','Reference budget'].forEach((h,i)=>text(s,h,[515,780,925][i],255,[245,125,220][i],20,{size:'11pt',color:C.muted,bold:true}))
    rows.forEach((r,i)=>{ const y=292+i*62; rect(s,505,y,680,48,C.white,10,'#E2E8E4'); r.forEach((v,j)=>text(s,v,[520,780,925][j],y+14,[235,120,220][j],20,{size:'13pt',bold:j===2,color:j===2?C.green:C.ink})); })
    text(s,'Total selected-crop budget',515,503,260,20,{size:'13pt',bold:true}); text(s,'₹1,76,679',960,500,200,26,{size:'19pt',bold:true,color:C.green,align:'right'}); footer(s, 5)
  }
  // 6 Feature set
  { const s = deck.slides.add(); s.background.fill = C.cream; title(s, 'Core farmer tools in one workspace', 'Each module uses saved farm information where it is relevant')
    const features = [['Crop recommendation','Multi-crop selection, land allocation, suitability results'],['Weather and climate','Location-based current conditions and forecast'],['AI chat','Agricultural questions in English, Hindi, and Marathi'],['Disease detection','Leaf image upload, camera capture, diagnosis guidance'],['Crop intelligence','Crop success score and risk index'],['Seasonal planning','Crop calendar and cultivation guidance']]
    features.forEach(([h,b],i)=>{ const col=i%3,row=Math.floor(i/3),x=72+col*385,y=185+row*205; card(s,x,y,340,165,h,b,[C.green,C.gold,C.red][col])}); footer(s,6)
  }
  // 7 Tech
  { const s=deck.slides.add(); s.background.fill=C.white; title(s,'Architecture separates web, API, data, and AI','The design keeps keys on the backend and saves farmer-specific plans')
    const boxes=[['React frontend','Conversation workflow, dashboards, MediaRecorder, responsive UI',72,215,C.green],['FastAPI backend','Authentication, crop plans, weather, budget reference APIs',440,215,C.forest],['Persistent farmer data','Profile, recommendations, allocations, budget revisions',808,215,C.gold],['AI and data services','OpenAI Whisper when configured, Ollama, weather and market services',440,465,C.red]]
    boxes.forEach(([h,b,x,y,accent])=>{rect(s,x,y,300,135,C.cream,18,C.line);rect(s,x,y,300,8,accent,5);text(s,h,x+20,y+28,260,25,{size:'16pt',bold:true});text(s,b,x+20,y+62,260,48,{size:'12pt',color:C.muted})});
    text(s,'Farmer browser',185,393,155,24,{size:'14pt',color:C.green,bold:true,align:'center'});text(s,'Secure API requests',530,393,155,24,{size:'14pt',color:C.green,bold:true,align:'center'});text(s,'Saved records',875,393,155,24,{size:'14pt',color:C.green,bold:true,align:'center'}); footer(s,7)
  }
  // 8 Trust and constraints
  { const s=deck.slides.add(); s.background.fill=C.cream; title(s,'The app labels estimates and missing data clearly','The project avoids presenting uncertain farm information as a guarantee')
    card(s,72,190,520,190,'What AgroTech AI shows','Historical cultivation-cost references, available market records, crop-fit analysis, and saved farmer inputs.',C.green)
    card(s,688,190,520,190,'What AgroTech AI does not claim','Guaranteed yield, guaranteed profit, unverified current prices, or a forced diagnosis when image confidence is low.',C.red)
    rect(s,72,450,1136,100,C.white,18,C.line); text(s,'Data configuration matters',100,475,240,24,{size:'17pt',bold:true,color:C.forest}); text(s,'Live mandi data and voice transcription need configured provider credentials. The app reports unavailable services clearly instead of inventing results.',360,470,790,42,{size:'14pt',color:C.muted}); footer(s,8)
  }
  // 9 Demo
  { const s=deck.slides.add(); s.background.fill=C.white; title(s,'Recommended presentation demo sequence','Show one complete farmer journey from crop selection to budget planning')
    const demo=[['1','Create a farmer profile','Save the farm location, land area, soil and water information.'],['2','Select crops in Crop Recommendation','Choose multiple crops from categories or add a custom crop.'],['3','Allocate land and save the final plan','Confirm only the crops the farmer intends to grow.'],['4','Open Budget Optimizer','Show crop-wise allocated land, calculated references, total plan budget, and remaining amount.'],['5','Ask AgroTech AI','Demonstrate a crop, disease, weather, or market question.']]
    demo.forEach(([n,h,b],i)=>{const y=170+i*88;rect(s,100,y,46,46,C.green,23);text(s,n,100,y+12,46,20,{size:'15pt',color:C.white,bold:true,align:'center'});text(s,h,175,y+3,390,23,{size:'16pt',bold:true});text(s,b,175,y+31,830,30,{size:'13pt',color:C.muted})}); footer(s,9)
  }
  // 10 Close
  { const s=deck.slides.add(); s.background.fill=C.forest; s.images.add({ blob: await bytes(path.join(workspace,'frontend web/public/images/farm/modern-greenhouse.jpg')),contentType:'image/jpeg',alt:'Modern greenhouse farming',fit:'cover',position:{left:680,top:0,width:600,height:720}});rect(s,680,0,600,720,'#0E493780')
    text(s,'AgroTech AI',72,106,400,34,{size:'22pt',color:C.gold,bold:true});text(s,'A practical digital assistant\nfor better farm decisions',72,178,520,130,{size:'35pt',color:C.white,bold:true});text(s,'Thank you',72,410,270,36,{size:'24pt',color:C.white,bold:true});text(s,'Questions and live demo',72,460,320,28,{size:'17pt',color:'#DDEFE6'});text(s,'Crop planning  •  Budgeting  •  Guidance',72,620,400,24,{size:'13pt',color:'#DDEFE6'})
  }
  const pptx = await PresentationFile.exportPptx(deck); await pptx.save(candidate)
}
main().catch((e)=>{console.error(e);process.exit(1)})
