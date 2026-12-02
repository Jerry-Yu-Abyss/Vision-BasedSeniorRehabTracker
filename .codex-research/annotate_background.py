from pathlib import Path
import re
from docx import Document
from docx.shared import Pt, RGBColor
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.enum.text import WD_LINE_SPACING

def disable_grid(p):
    pr = p._p.get_or_add_pPr()
    node = pr.find(qn('w:snapToGrid'))
    if node is None:
        node = OxmlElement('w:snapToGrid')
        pr.append(node)
    node.set(qn('w:val'), '0')

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / '紙本文件/第7組_高齡者復健動作紀錄與建議系統_專題.docx'
out = ROOT / '紙本文件/第7組_高齡者復健動作紀錄與建議系統_研究背景論文標註版_15篇.docx'
doc = Document(source)
background = [
    '隨著人口成長與高齡化，復健服務需求持續增加[1]；臺灣長期照護需求亦呈現增加趨勢[2]。復健專業人員除提供治療外，亦需完成臨床紀錄；相關研究指出，人工輸入與紀錄作業會占用時間，並造成臨床照護負擔[3]。另有中風復健中心的品質改善研究發現，原有人工紙本登錄與重複彙整流程耗時，透過數位資料蒐集與分析工具可節省部分行政作業時間[4]。',
    '在高齡者運動監測方面，已有研究運用單一攝影機與深度學習，辨識高齡者復健運動並估算關節角度、動作次數與活動範圍，顯示影像姿態分析具有輔助動作量化的可行性[5]。另有採用Kinect的居家互動運動指導系統，結合動作追蹤、即時回饋與歷次表現紀錄，提供高齡者運動輔助系統的設計參考[6]。',
    '在技術基礎方面，OpenPose可由影像辨識人體二維關鍵點[7]；OpenCap則結合兩部以上智慧型手機影片與肌肉骨骼模擬，估算人體運動學與動力學資訊[8]。單一攝影機影片亦已用於預測步行速度、步頻及膝關節角度等步態指標[9]，而上肢研究則將姿態估計角度與照片量角結果比較，提供肩、肘角度量測的驗證依據[10]。這些研究為本專題擷取關節位置與建立動作量化指標提供方法參考。',
    '在應用與驗證方面，大型復健運動影片資料集研究指出，受測者姿勢與拍攝視角可能影響關鍵點偵測品質[11]；高齡者椅上運動研究則以單一攝影機與關節角度區分正確及錯誤動作[12]。另有研究以具LiDAR功能的iPad進行坐站、起走與簡易身體功能量表的自動評分，並與專業人員評分比較[13]；針對肌少症長者的隨機對照試驗，亦已將三維姿態估計納入遠距太極訓練，並比較不同訓練模式[14]。不過，不同姿態估計方法與標記式動作捕捉的三維關節中心位置仍可能存在系統性差異，因此量測結果須依動作、設備及使用情境驗證[15]。',
    '因此，本組希望探討如何運用攝影機與人體姿態分析，協助專業人員擷取復健動作資訊、彙整歷次紀錄並追蹤既定目標，預期減少重複記錄負擔，提升掌握長者復健狀況的效率。本系統定位為專業人員的紀錄與追蹤輔助，不取代專業評估與復健決策；上述效益仍須透過本系統的實際測試確認。'
]
background_paragraphs = [doc.paragraphs[8]]
background_paragraphs[0].text = background[0]
for text in background[1:]:
    p = doc.add_paragraph(text)
    background_paragraphs[-1]._p.addnext(p._p)
    background_paragraphs.append(p)
for p in background_paragraphs:
    disable_grid(p)
    p.paragraph_format.line_spacing = Pt(16)
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.keep_together = True
    p.paragraph_format.first_line_indent = Pt(22)
    for run in p.runs:
        run.font.name = '微軟正黑體'
        run.font.size = Pt(11)
        run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '微軟正黑體')
doc.paragraphs[7].paragraph_format.page_break_before = True

refs = [
    ('1', '全球復健需求估計',
     'Cieza, A., Causey, K., Kamenov, K., Wulf Hanson, S., Chatterji, S., & Vos, T. (2020). Global estimates of the need for rehabilitation based on the Global Burden of Disease study 2019: a systematic analysis for the Global Burden of Disease Study 2019. The Lancet, 396(10267), 2006–2017.',
     '10.1016/S0140-6736(20)32340-0',
     '支持復健服務需求增加及其與人口成長、高齡化的關聯。研究估計2019年全球約24.1億人有可受益於復健的健康狀況，較1990年增加63%。研究對象涵蓋各年齡層，不是僅針對長者。'),
    ('2', '臺灣長期照護需求推估',
     'Yue, J. C., Wang, H.-C., & Liou, Y. (2024). Using the Taiwan National Health Insurance Database to explore the need for long-term care. The Geneva Papers on Risk and Insurance - Issues and Practice, 49, 400–416.',
     '10.1057/s41288-024-00323-2',
     '支持臺灣長照需求可能增加的趨勢。研究以健保資料庫中的13類長照相關重大傷病建立推估；其長照人口定義與模型假設，不能直接視為現行長照服務人數統計。'),
    ('3', '復健治療師的臨床紀錄負擔',
     'Schwartz-Dillard, J., Ng, T., Villegas, J., Johnson, D., & Murray-Weir, M. (2024). Electronic documentation burden among outpatient rehabilitation therapists: a qualitative descriptive study and quality improvement initiative. Journal of the American Medical Informatics Association, 31(10), 2347–2355.',
     '10.1093/jamia/ocae192',
     '支持紀錄與人工輸入會占用復健治療師的時間、影響臨床照護。研究訪談13名門診復健治療師，主要探討電子紀錄負擔，不能單獨用來證明手寫紀錄的跨次比較效率。'),
    ('4', '復健中心紙本登錄與資料彙整流程改善',
     'Macchiavello, D., Blackhouse, J., Clark, J., et al. (2024). Releasing time to care: a quality improvement project aimed to increase direct rehabilitation time in a Stroke Rehabilitation Centre. BMJ Open Quality, 13, e003043.',
     '10.1136/bmjoq-2024-003043',
     '支持人工紙本登錄與重複彙整可能耗時，以及數位工具改善流程可節省行政時間。該研究處理中風復健服務時間的登錄與申報，並非攝影機動作辨識系統的效益驗證。'),
    ('5', '單一攝影機評估高齡者運動表現',
     'Stefanova, V., Maeyens, E., Brughmans, J., et al. (2026). Deep learning-based physical exercise assessment of older adults using single-camera videos. PLOS Digital Health, 5(8), e0001576.',
     '10.1371/journal.pdig.0001576',
     '支持單一攝影機、姿態估計與深度學習可用於高齡者運動辨識及動作量化。研究納入7名65至94歲照護機構住民，分析6種復健運動及關節角度、次數、活動範圍等指標；樣本較小，仍須擴大驗證，不能據此宣稱本專題已提升復健療效。')
]
refs.extend([
    ('6', '高齡者居家互動運動指導與表現紀錄',
     'Ofli, F., Kurillo, G., Obdržálek, Š., Bajcsy, R., Jimison, H. B., & Pavel, M. (2016). Design and Evaluation of an Interactive Exercise Coaching System for Older Adults: Lessons Learned. IEEE Journal of Biomedical and Health Informatics, 20(1), 201–212.',
     '10.1109/JBHI.2015.2391671',
     '支持結合動作追蹤、即時回饋與歷次表現紀錄的系統設計。研究以Kinect進行6名獨立生活長者的居家先導測試；Kinect是深度感測設備，不能直接推論普通RGB攝影機具有相同效果。'),
    ('7', 'OpenPose人體關鍵點辨識技術',
     'Cao, Z., Hidalgo, G., Simon, T., Wei, S.-E., & Sheikh, Y. (2021). OpenPose: Realtime Multi-Person 2D Pose Estimation Using Part Affinity Fields. IEEE Transactions on Pattern Analysis and Machine Intelligence, 43(1), 172–186.',
     '10.1109/TPAMI.2019.2929257',
     '提供由影像辨識人體二維關鍵點的方法依據。此為電腦視覺方法研究，並非高齡者復健療效驗證；年份採正式期刊卷期的2021年。'),
    ('8', '以智慧型手機影片估算人體運動資訊',
     'Uhlrich, S. D., Falisse, A., Kidziński, Ł., et al. (2023). OpenCap: Human movement dynamics from smartphone videos. PLOS Computational Biology, 19(10), e1011462.',
     '10.1371/journal.pcbi.1011462',
     '支持影片、姿態估計與肌肉骨骼模擬結合的運動量測方法。原論文使用兩部以上智慧型手機，不能當作單鏡頭系統已達到相同量測精度的證據。'),
    ('9', '以單一攝影機影片預測步態指標',
     'Kidziński, Ł., Yang, B., Hicks, J. L., Rajagopal, A., Delp, S. L., & Schwartz, M. H. (2020). Deep neural networks enable quantitative movement analysis using single-camera videos. Nature Communications, 11, 4054.',
     '10.1038/s41467-020-17807-z',
     '支持從影片關鍵點序列預測步速、步頻、膝關節角度及步態偏差指標的方法。主要驗證資料來自腦性麻痺兒童，應作為技術參考，不能直接視為高齡者族群的有效性證明。'),
    ('10', '以照片量角驗證上肢姿態估計角度',
     'Fan, J., Gu, F., Lv, L., et al. (2022). Reliability of a human pose tracking algorithm for measuring upper limb joints: comparison with photography-based goniometry. BMC Musculoskeletal Disorders, 23, 877.',
     '10.1186/s12891-022-05826-4',
     '支持將OpenPose估算的上肢關節角度與人工照片量角比較。研究納入30名健康年輕成人；肩、肘角度結果較佳，腕部表現有所不同，且不能直接外推至長者或動態訓練。'),
    ('11', '大型復健影片資料集的關鍵點偵測驗證',
     'Adolf, J., Dolezal, J., Kutilek, P., Hejda, J., & Lhotska, L. (2022). Single Camera-Based Remote Physical Therapy: Verification on a Large Video Dataset. Applied Sciences, 12(2), 799.',
     '10.3390/app12020799',
     '支持受測者姿勢、拍攝視角與身體部位會影響偵測品質的設計考量。研究分析逾兩千種運動影片，以OpenPose回報的關鍵點信心值評估偵測品質，並非直接量測關節角度的絕對誤差。'),
    ('12', '單鏡頭與關節角度評估高齡者椅上運動',
     'Qi, T., Iwamoto, M., Choi, D., Kida, N., & Kuwahara, N. (2025). Frailty-Focused Movement Monitoring: A Single-Camera System Using Joint Angles for Assessing Chair-Based Exercise Quality. Sensors, 25(13), 3907.',
     '10.3390/s25133907',
     '支持以單鏡頭姿態估計與關節角度特徵分類長者椅上運動的正確與錯誤執行。研究納入20名長者，屬初步驗證，尚不能視為各類復健動作或居家環境均有效。'),
    ('13', '無標記動作捕捉自動評分身體功能測試',
     'Bertrand, J. K., McNeely, M. L., Bates, J., et al. (2026). Validation of a markerless motion capture app for automated scoring of sit-to-stand, timed up and go, and short physical performance battery tests in adults with chronic disease. PLOS Digital Health, 5(1), e0001172.',
     '10.1371/journal.pdig.0001172',
     '支持功能性動作測試自動評分與專業人員評分一致性的驗證方式。研究納入228名慢性病成人，平均年齡61.6歲，使用具LiDAR功能的iPad；不能直接等同一般單鏡頭RGB設備。'),
    ('14', '三維姿態估計用於肌少症長者遠距訓練',
     'He, S., Meng, D., Wei, M., Guo, H., Yang, G., & Wang, Z. (2024). Proposal and validation of a new approach in tele-rehabilitation with 3D human posture estimation: a randomized controlled trial in older individuals with sarcopenia. BMC Geriatrics, 24, 586.',
     '10.1186/s12877-024-05188-7',
     '支持姿態估計結合高齡者遠距運動介入的研究方向。75名60至75歲肌少症長者分為面授、一般遠距及AI遠距組，進行3個月太極訓練；研究未發現期末組間顯著差異，不能據此宣稱AI優於面授或已證實兩者等效。'),
    ('15', '姿態估計三維關節中心位置的誤差驗證',
     'Needham, L., Evans, M., Cosker, D. P., et al. (2021). The accuracy of several pose estimation methods for 3D joint centre localisation. Scientific Reports, 11, 20673.',
     '10.1038/s41598-021-00212-x',
     '支持對姿態量測進行外部驗證及保留專業判斷的必要性。研究比較多種姿態估計方法與標記式動作捕捉，發現髖、膝關節中心位置存在系統性差異；不能將影像估算數據視為所有情境下均等同標記式量測。')
])

assert len(refs) == 15
assert {int(n) for n in re.findall(r'\[(\d+)\]', '\n'.join(background))} == set(range(1, 16))

# Keep the background together on a new page and let references flow after it.
heading = doc.add_paragraph('研究背景參考論文', style='Heading 1')
heading.paragraph_format.page_break_before = True
for n, label, citation, doi, evidence in refs:
    h = doc.add_paragraph(f'[{n}] {label}')
    h.paragraph_format.keep_with_next = True
    h.paragraph_format.space_before = Pt(10)
    h.paragraph_format.space_after = Pt(3)
    h.runs[0].bold = True
    p = doc.add_paragraph(citation)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    p = doc.add_paragraph('DOI：https://doi.org/' + doi)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    p = doc.add_paragraph('對應敘述與適用範圍：' + evidence)
    p.paragraph_format.space_after = Pt(8)

reference_start = next(i for i, p in enumerate(doc.paragraphs) if p._p is heading._p)
for p in doc.paragraphs[reference_start + 1:]:
    disable_grid(p)
    if p.style.name != 'Heading 1':
        p.paragraph_format.line_spacing = Pt(14)
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        for run in p.runs:
            run.font.name = '微軟正黑體'
            run.font.size = Pt(10.5)
            run.font.color.rgb = RGBColor(0, 0, 0)
            run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '微軟正黑體')
doc.save(out)
print(out)
