import io
from pathlib import Path
import pypdf

def create_sample_mrpl_pdf(output_path: Path) -> bytes:
    """Generate a clean 3-page MRPL industrial SOP PDF."""
    # PDF specification template with 3 distinct pages
    raw_pdf = b"""%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R 4 0 R 5 0 R] /Count 3 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 6 0 R >> >> /Contents 7 0 R >> endobj
4 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 6 0 R >> >> /Contents 8 0 R >> endobj
5 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 6 0 R >> >> /Contents 9 0 R >> endobj
6 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj
7 0 obj << /Length 260 >> stream
BT
/F1 12 Tf
50 720 Td
(MRPL Refineries Division - Hydrocracker Unit SOP) Tj
/F1 10 Tf
0 -25 Td
(Section 1: Process Safety & Toxic Gas Protocols) Tj
0 -20 Td
(Hydrogen Sulfide H2S continuous monitoring is active at Column D-104.) Tj
0 -20 Td
(Permissible Exposure Limit PEL is strictly 10 ppm 8-hour TWA.) Tj
0 -20 Td
(Exceeding 10 ppm triggers mandatory sounding of plant evacuation horn.) Tj
ET
endstream
endobj
8 0 obj << /Length 260 >> stream
BT
/F1 12 Tf
50 720 Td
(MRPL Refineries Division - Hydrocracker Unit SOP) Tj
/F1 10 Tf
0 -25 Td
(Section 2: Centrifugal Feed Pump P-101 Operational Envelope) Tj
0 -20 Td
(Operating pressure envelope: 142 bar +/- 3.5 bar under continuous control.) Tj
0 -20 Td
(Vibration baseline: SKF 7314 bearings must remain below 4.5 mm/s RMS.) Tj
0 -20 Td
(Zone C vibration levels require corrective maintenance within 48 hours.) Tj
ET
endstream
endobj
9 0 obj << /Length 270 >> stream
BT
/F1 12 Tf
50 720 Td
(MRPL Refineries Division - Hydrocracker Unit SOP) Tj
/F1 10 Tf
0 -25 Td
(Section 3: Emergency Shutdown & Isolation Matrix) Tj
0 -20 Td
(Level 1 ESD activates automated fail-closed isolation valves XV-101 and XV-102.) Tj
0 -20 Td
(Depressurization system routes hydrocarbon inventory to Flare Stack FS-201.) Tj
0 -20 Td
(Operator sign-off and Lead Shift Engineer authorization required.) Tj
ET
endstream
endobj
xref
0 10
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000130 00000 n 
0000000244 00000 n 
0000000358 00000 n 
0000000472 00000 n 
0000000540 00000 n 
0000000854 00000 n 
0000001168 00000 n 
trailer << /Size 10 /Root 1 0 R >>
startxref
1492
%%EOF"""

    reader = pypdf.PdfReader(io.BytesIO(raw_pdf))
    writer = pypdf.PdfWriter()
    writer.append(reader)
    writer.add_metadata({
        "/Title": "MRPL Hydrocracker Unit SOP",
        "/Author": "MRPL Process Safety Team",
        "/Subject": "Refinery Operating Procedures and Safety Limits",
        "/Producer": "MRPL Sovereign AI Ingestion Engine"
    })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as f:
        writer.write(f)

    with open(output_path, "rb") as f:
        return f.read()

if __name__ == "__main__":
    target = Path(__file__).parent / "samples" / "mrpl_sample_sop.pdf"
    content = create_sample_mrpl_pdf(target)
    print(f"Generated sample PDF at: {target} ({len(content)} bytes)")
