# Thai PDF Pipeline

PDF → เก็บหลักฐานใน SQLite → ซ่อม Unicode → ตรวจ PDF → แปลงเป็น Markdown

โปรเจกต์นี้ทำงานแยกจาก `07_text-recovery` ได้ ใช้ฟอนต์อ้างอิงและข้อมูลจาก PDF
ที่นำเข้าเพิ่มได้เรื่อย ๆ ไม่มีรายชื่อเอกสารตายตัวใน recovery ส่วน Markdown
ใช้เพียง `convert.py`, `thai_cells.py`, `thai_text.py` และ exporter ของ Docling

## เริ่มใช้งาน

ต้องมี `uv`, Python 3.12 และโมเดล Docling ใน Hugging Face cache ของเครื่อง
ปิด OCR และใช้โมเดลแบบ offline; setup ติดตั้ง dependency แต่ไม่ดาวน์โหลดโมเดล

```sh
./setup.sh

# เริ่มคลังด้วยคู่มือทั้งชุด โดยยังไม่แปลง Markdown
./run.sh experiment/pdfs --references experiment/fonts --ingest-only

# ซ่อม PDF หนึ่งไฟล์ด้วยคลังล่าสุด
./run.sh experiment/pdfs/handheld-vacuum-cleaner.pdf --output results/vacuum-01

# รันทั้งโฟลเดอร์: เก็บหลักฐานทุกไฟล์ก่อน แล้วจึงซ่อมแต่ละไฟล์
./run.sh experiment/pdfs --references experiment/fonts --output results/batch-01

# ดูสถานะคลัง
./run.sh --status

# ทดลองทั้งชุดด้วยฐานทดลองใหม่ และตรวจผล
.venv/bin/python experiment/run.py
```

ฐานปกติอยู่ที่ `data/knowledge.sqlite`; เปลี่ยนได้ด้วย `--knowledge PATH`
ค่าเริ่มต้นของฟอนต์คือ `data/fonts` ซึ่งเป็น symlink ไปที่
`/Users/pasitk.hu/30_resources/font` จึงไม่ต้องคัดลอกฟอนต์และไม่ต้องระบุ
`--references` ในการรันปกติ เปลี่ยน directory เฉพาะครั้งได้ด้วย flag นี้
การใช้ revision เก่าจะอ่านข้อมูลใน SQLite โดยไม่โหลดฟอนต์กลางใหม่
เมื่อย้ายเครื่อง ให้สร้าง symlink นี้ใหม่หรือระบุ `--references` เอง
การรันปกติจะตรวจ hash ของไฟล์ฟอนต์ และสร้าง reference index เฉพาะ hash ที่ยังไม่มี
ใน SQLite ฟอนต์ที่อ่านไม่ได้ถูกข้ามพร้อมบันทึกเหตุผลใน `reference_errors` และจำนวน
ใน `--status` หากแก้ไฟล์จน hash เปลี่ยน ระบบจะลองนำเข้าใหม่
ฟอนต์อ้างอิงรับ TTF, OTF และ ZIP แบบ recursive ผ่าน `--references DIRECTORY`
เมื่อฟอนต์ถูกนำเข้าแล้ว สามารถใช้ฐานเดิมได้โดยไม่ต้องระบุ directory ฟอนต์อีก
การนำเข้า PDF เดิมหรือฟอนต์เดิมซ้ำไม่เพิ่มหลักฐานหรือ revision ซ้ำ

## ผลลัพธ์

`--output` ต้องเป็น directory ใหม่ ต้นฉบับไม่ถูกแก้
สำหรับ batch แต่ละไฟล์มี directory ชื่อและ hash ของ PDF พร้อม `summary.json` กลาง

| สถานะ | ผลลัพธ์ | Exit code |
|---|---|---|
| accepted | repaired.pdf, document.md, report.json | 0 |
| partial | สามไฟล์เช่นกัน แต่ report ระบุส่วนที่ยังยืนยันไม่ได้ | 3 |
| rejected | report.json; อินพุตเข้ารหัส/ไม่มีข้อความ/ไม่สามารถอ่านต่อได้ | 2 |
| failed | report.json; การแปลงหรือการตรวจผลล้มเหลว | 1 |

Batch คืน failed ก่อน rejected ก่อน partial; accepted เมื่อทุกไฟล์ accepted
การตั้งค่าผิดหรือ output มีอยู่แล้วคืน 2 การมี Markdown ไม่ได้แปลว่าทุกอักษรถูกต้อง
วิธี offset ที่ผ่านเกณฑ์ให้ accepted ตามกฎรุ่นแรก แต่ระบุ `approximate: true`
ใน report ส่วน partial อาจมี `�` และ PDF ที่ยังมี mapping ไม่ครบ

## คลังเรียนรู้อะไร

- เก็บ observations จาก ToUnicode เดิม, รูปร่าง/features, family/style และ hash ต้นทาง
- ใช้เฉพาะ outline ที่เทียบกับฟอนต์อ้างอิงแล้วได้คำตอบเดียวเป็น source label
- รวม Regular profiles เมื่ออย่างน้อย 10 รหัสมี outline ตรงกัน และรหัสร่วมไม่ขัดแย้ง
  ไม่รวมด้วยชื่อฟอนต์อย่างเดียว และไม่รวมต่อเป็นสายเมื่อสมาชิกบางคู่ไม่เข้ากัน
- Light/Medium/Bold ต้องมี target anchors อย่างน้อย 10 และไม่มี known-label conflicts
- SemiBold/Italic ใช้ offset + coarse features + nearby anchors สำหรับ Aktiv ในช่วง
  `0390–03E0` ที่เคยทดลอง ต้องมี offset support ≥5 และผ่าน leave-code-out กับ
  leave-Unicode-out บน known target glyphs อย่างน้อย 5 ตัว ระยะของคำตอบใหม่ต้อง
  ไม่เกินระยะที่ผ่าน masked checks และต้องไม่มีคะแนนเสมอระหว่าง Unicode ต่างกัน
- Offset support นับ observation ต่อเอกสารต้นทาง/style/code ไม่ใช่จำนวนการนำเข้าซ้ำ
  หลายเอกสารอาจยังใช้ font build เดียวกัน จึงไม่ใช่หลักฐานอิสระทุกตัว
- ไม่ใส่คำตอบ transfer/offset กลับเป็นหลักฐานอิสระ; PDF ที่สร้างมี metadata
  ระบุคำตอบ inferred และเอกสารต้นทาง เพื่อไม่เพิ่ม anchor support จากผลของตัวเอง
- เก็บ report ของแต่ละ run พร้อม revision, policy, anchor codes และ evidence IDs
  หากหลักฐานขัดแย้ง ข้ามการซ่อมที่เกี่ยวข้องและแสดงใน report ไม่มีการเดาคำภาษาไทย

ข้อมูลกลางเป็น SQLite local schema v1: references, documents, per-subset profiles
และ run reports รายการหลักฐานไม่ถูกเขียนทับ เผยแพร่การนำเข้าแต่ละ PDF ใน transaction
เดียว และ freeze revision ก่อนเริ่ม batch repair เก็บ signatures/features แทนการอ่าน
PDF เก่าทุกครั้ง สำรอง SQLite หลังจบการรันและปิดโปรแกรม; รุ่นแรกยังไม่มี server

## รันซ้ำ

รันไฟล์ที่เคย partial ใหม่ด้วย output directory ใหม่เมื่อมีหลักฐานเพิ่ม ไม่มีการ
retry เบื้องหลังและไม่เขียนทับผลเก่า หากต้องการใช้หลักฐานรุ่นเดิม:

```sh
./run.sh input.pdf --knowledge data/knowledge.sqlite --knowledge-revision 8 --output results/replay-01
```

Replay ไม่ ingest PDF หรือ references เพิ่ม แต่บันทึก run report ได้
Revision เดิมให้ mapping decisions เดิมเมื่อ code/policy version เดิม; ไม่รับรอง
byte-identical PDF หรือ layout เมื่อเปลี่ยน dependency/model versions

## ตรวจสอบ

```sh
.venv/bin/python -m unittest test_pipeline -v
```

ทดสอบการเรียนรู้เพิ่ม, input order, idempotency, known conflicts, build compatibility,
23 mapping ของเครื่องดูดฝุ่น, masked checks 62 glyphs และการเผยแพร่ partial/failure
ชุดนี้เป็น regression ของข้อมูลเดิม ยังไม่ได้พิสูจน์ความถูกต้องกับทุก font build
หรือเอกสารใหม่ arbitrary ฟอนต์อื่นใช้ exact references; ไม่ใช้ Aktiv offset กับ family อื่น

## ทดสอบ TrueX local corpus

```sh
.venv/bin/python experiment/truex_corpus.py "/path/to/TrueX device manuals" --output experiment/results/truex-new-run
```

สำรวจทุก PDF และทุกตระกูลฟอนต์ เก็บหลักฐานครบ corpus ก่อนซ่อม ใช้สำเนา SQLite
ใน directory ทดลอง ไม่แก้ฐานปกติหรือ PDF ต้นฉบับ เทียบ Regular reference เดิม
กับฟอนต์ทั้งหมด โดยให้ทั้งสองกรณีใช้ observations ชุดเดียวกันเพื่อแยกผลของฟอนต์
ที่เพิ่มมาออกจากผลของการสะสมเอกสารใหม่

`summary.json` แยกจำนวน mapping U+FFFD, จำนวนครั้งที่ใช้รหัส unknown ใน PDF,
จำนวน `�` จาก pdftotext และจำนวน `�` ใน Markdown ตัวเลขเหล่านี้ไม่ใช่เกณฑ์เดียวกัน
การตรวจ mappings รองรับ bfchar/bfrange ผ่าน parser ของ pypdf ที่ pin ไว้ แต่ recovery
ยังใช้ข้อจำกัด bfchar/Identity ของรุ่นแรก เก็บ unknown ที่มี mapping แต่ไม่ได้ใช้
แยกจากรหัสที่ใช้งานจริง และไม่ได้ถือฟอนต์ที่ไม่มี ToUnicode ว่าอ่านถูกอัตโนมัติ

ตรวจ page content streams และ embedded font bytes ของสำเนาที่มีการแก้ไข จากนั้น
แปลง Markdown สำหรับไฟล์ที่ pdftotext ก่อนซ่อมพบ `�` โดยแยก process ต่อไฟล์
และเก็บ log/timeout ใช้ `--skip-markdown` หากต้องการตรวจเฉพาะ PDF recovery
ผลเป็นการวัดการลด unknown characters ไม่ใช่การวัดความถูกต้องทุกคำหรือ layout

## ข้อมูลทดลองและ license

`experiment/manifest.json` บันทึก hash/provenance ของคู่มือจริง 5 ไฟล์ ฟอนต์ Regular
และ PDF ควบคุม 2 ไฟล์ เก็บไฟล์ฟอนต์ที่มีอยู่เดิมโดยไม่เปลี่ยนชื่อภายใน
คู่มือ Smart Camera 5 มี KozGoPr6N ที่ยังไม่มี supported mapping จึงออก partial
แม้ซ่อมส่วน Aktiv ได้ ส่วนคู่มืออีก 4 ไฟล์คาดว่า accepted
การรันชุดเดิมพบ warning ของ Docling ในตาราง cooker: 1 จาก 32 PDF cells ไม่เข้า
row/column band และถูกตัดจากการจับคู่ตาราง สถานะ accepted ตรวจขั้น recovery
ไม่ใช่การรับรองความครบของ layout/ตาราง; exporter แบบ minimal อาจต่างจาก parser เดิม

เก็บ LICENSE และ NOTICE.md เมื่อคัดลอกโค้ด สิทธิ์ใน PDF และฟอนต์ตัวอย่างยังเป็น
ของเจ้าของเดิม ไม่มีการให้สิทธิ์เผยแพร่ฟอนต์เพิ่มเติมจากโปรเจกต์นี้

## แผ่นพับหลายช่องและการตรวจ Markdown

Exporter เปิด `traverse_pictures=True` เพื่อเก็บข้อความใต้ picture และบันทึก
`markdown_quality` ใน report ถ้าข้อความ BODY ที่ Docling อ่านได้ไม่อยู่ใน Markdown
จะเป็น partial; ถ้าไม่มีเนื้อหาอ่านได้ จะเป็น failed และเผยแพร่เฉพาะ report
ข้อความใต้ picture ที่ยังใช้ลำดับเดิมของ Docling จะเป็น partial เพื่อให้ตรวจลำดับก่อน
การตรวจ coverage เทียบข้อความหลังตัด whitespace/escape ไม่ใช่การรับรองว่าอ่านข้อความ
จาก PDF ครบทุกจุด และไม่ตรวจจำนวนสำเนาของข้อความใน exporter ปกติ

สำหรับแผ่นพับ Smart Plug ให้ระบุขอบเขตช่องที่ตรวจจากภาพต้นฉบับแล้ว:

```sh
./run.sh '/path/to/03 TDG Smart Plug User Manual-TH 20220614.pdf' \
  --panel-layout layouts/smart-plug.json --output results/smart-plug-panels

.venv/bin/python -m unittest test_pipeline test_reading_order -v
```

`layouts/smart-plug.json` ผูกกับ SHA-256 ของ PDF ต้นฉบับและขนาดหน้า
ใช้พิกัด PDF points แบบ TOPLEFT; array `panels` เป็นลำดับอ่านที่ตรวจแล้ว
อ่านแต่ละช่องจากบนลงล่าง และเศษข้อความบรรทัดเดียวกันจากซ้ายไปขวา
ผลมีหัวข้อ `Panel 01` ถึง `Panel 14` และ report เก็บ text refs ของแต่ละช่อง
โมดูล `panel_order.py` ใช้ได้กับ layout ที่กำหนดเอง ไม่เดาลำดับช่องอัตโนมัติ
ข้อความคร่อมช่อง/นอกขอบเขต ช่องว่าง ไม่มี provenance หรือมี table/key-value
จะหยุดด้วย failed เพื่อไม่ส่งออกเนื้อหาที่ตีความไม่ชัดเจน

Panel export ใช้เฉพาะข้อความ BODY ที่อ่านได้แล้ว ไม่รักษาภาพ ตาราง หรือรูปแบบ
หัวข้อ/list เดิม และไม่รับรองข้อความภายใน screenshots ต้องตรวจแยกเมื่อจำเป็น
CLI `convert.py --panel-layout` ใช้ได้เช่นกัน แต่ไม่ซ่อม ToUnicode ด้วยคลังหลักฐาน
และไม่มี report/status; งานที่ต้องตรวจคุณภาพควรใช้ `run.sh`

ดูผลทดลองและข้อจำกัดใน [experiment/panel-reading-order.md](experiment/panel-reading-order.md)
PDF/ฟอนต์ทดลองและฐาน SQLite เป็นข้อมูล local ที่ไม่รวมใน Git; เครื่องอื่นต้อง
จัดหาแหล่งข้อมูลตาม `experiment/manifest.json` และฟอนต์อ้างอิงก่อนรันทดสอบเดิม

### Smart Robot Cleaner trial

ใช้ `--panel-layout layouts/smart-robot-cleaner-th.json` กับ PDF ภาษาไทยที่ตรง hash
ได้ 29 ช่องและเก็บ extracted text ครบ 431 รายการ แต่ผลยังเป็น partial:
คอลัมน์ภายในช่องสลับบรรทัด ตารางเสียโครงสร้าง และค่าข้อมูลจำเพาะบางส่วนไม่ถูกอ่าน
ดู [ผลทดลอง Robot Cleaner](experiment/robot-panel-trial.md)
`review_issues` ใน layout เป็นข้อจำกัดที่ตรวจพบจากต้นฉบับ ส่งต่อเข้า report และ
ทำให้สถานะเป็น partial แม้ coverage ของ extracted text ผ่าน เพื่อไม่อ้างว่าข้อความ
บน PDF ครบจากจำนวน TextItems เพียงอย่างเดียว
