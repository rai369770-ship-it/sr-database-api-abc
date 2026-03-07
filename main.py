import base64
import io
from typing import Any, Dict, List, Optional, Tuple, Union

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import code128, code39, eanbc, qr, usps
from reportlab.graphics.shapes import Drawing, Rect, Circle, Line, Ellipse, Polygon, PolyLine, String, Group, Wedge
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
from reportlab.lib.pagesizes import (
    A0, A1, A2, A3, A4, A5, A6,
    B0, B1, B2, B3, B4, B5, B6,
    LETTER, LEGAL, ELEVENSEVENTEEN,
    landscape, portrait,
)
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, inch, mm, pica
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    SimpleDocTemplate, BaseDocTemplate, Frame, PageTemplate,
    Paragraph, Spacer, Table, TableStyle, Image,
    PageBreak, CondPageBreak, KeepTogether, KeepInFrame,
    Flowable, HRFlowable, ListFlowable, ListItem,
    NextPageTemplate, FrameBreak,
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.graphics.charts.barcharts import VerticalBarChart, HorizontalBarChart
from reportlab.graphics.charts.linecharts import HorizontalLineChart
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.widgets.markers import makeMarker


app = FastAPI(
    title="PDF Generation API",
    version="1.0.0",
    description="Professional PDF generation service powered by ReportLab with full feature access.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


UNIT_MAP = {
    "pt": 1,
    "mm": mm,
    "cm": cm,
    "inch": inch,
    "pica": pica,
}

PAGESIZE_MAP = {
    "A0": A0, "A1": A1, "A2": A2, "A3": A3, "A4": A4, "A5": A5, "A6": A6,
    "B0": B0, "B1": B1, "B2": B2, "B3": B3, "B4": B4, "B5": B5, "B6": B6,
    "LETTER": LETTER, "LEGAL": LEGAL, "ELEVENSEVENTEEN": ELEVENSEVENTEEN,
}

ALIGNMENT_MAP = {
    "LEFT": TA_LEFT, "CENTER": TA_CENTER, "RIGHT": TA_RIGHT, "JUSTIFY": TA_JUSTIFY,
}


def resolve_unit(value: float, unit: str = "pt") -> float:
    return value * UNIT_MAP.get(unit, 1)


def resolve_pagesize(name: str, orientation: str = "portrait") -> Tuple[float, float]:
    size = PAGESIZE_MAP.get(name.upper(), A4)
    if orientation.lower() == "landscape":
        return landscape(size)
    return portrait(size)


def resolve_color(color_spec: Optional[Union[str, List[float], Dict[str, Any]]]) -> Any:
    if color_spec is None:
        return None
    if isinstance(color_spec, str):
        if color_spec.startswith("#"):
            return colors.HexColor(color_spec)
        return getattr(colors, color_spec, colors.black)
    if isinstance(color_spec, list):
        if len(color_spec) == 3:
            return colors.Color(color_spec[0], color_spec[1], color_spec[2])
        if len(color_spec) == 4:
            return colors.CMYKColor(color_spec[0], color_spec[1], color_spec[2], color_spec[3])
    if isinstance(color_spec, dict):
        if "cmyk" in color_spec:
            c = color_spec["cmyk"]
            return colors.CMYKColor(c[0], c[1], c[2], c[3])
        if "rgb" in color_spec:
            r = color_spec["rgb"]
            return colors.Color(r[0], r[1], r[2])
        if "hex" in color_spec:
            return colors.HexColor(color_spec["hex"])
    return colors.black


class FontRegistration(BaseModel):
    name: str
    fileBase64: str


class ColorSpec(BaseModel):
    value: Optional[Any] = None


class StrokeState(BaseModel):
    strokeColor: Optional[Any] = None
    fillColor: Optional[Any] = None
    lineWidth: Optional[float] = None
    lineCap: Optional[int] = None
    lineJoin: Optional[int] = None
    dashArray: Optional[List[float]] = None
    dashPhase: Optional[float] = 0


class TextOperation(BaseModel):
    op: str
    x: Optional[float] = 0
    y: Optional[float] = 0
    text: Optional[str] = None
    font: Optional[str] = None
    fontSize: Optional[float] = None
    fillColor: Optional[Any] = None
    strokeColor: Optional[Any] = None
    charSpace: Optional[float] = None
    wordSpace: Optional[float] = None
    rise: Optional[float] = None
    leading: Optional[float] = None
    renderMode: Optional[int] = None
    angle: Optional[float] = None
    pivot: Optional[str] = "start"
    maxWidth: Optional[float] = None
    alignment: Optional[str] = None
    lines: Optional[List[str]] = None
    truncate: Optional[bool] = False


class PathOperation(BaseModel):
    op: str
    points: Optional[List[float]] = None
    x: Optional[float] = None
    y: Optional[float] = None
    x1: Optional[float] = None
    y1: Optional[float] = None
    x2: Optional[float] = None
    y2: Optional[float] = None
    x3: Optional[float] = None
    y3: Optional[float] = None
    radius: Optional[float] = None
    startAng: Optional[float] = None
    extent: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    close: Optional[bool] = False
    stroke: Optional[int] = 1
    fill: Optional[int] = 0


class ShapeOperation(BaseModel):
    op: str
    x: Optional[float] = 0
    y: Optional[float] = 0
    x1: Optional[float] = None
    y1: Optional[float] = None
    x2: Optional[float] = None
    y2: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    radius: Optional[float] = None
    r1: Optional[float] = None
    r2: Optional[float] = None
    startAng: Optional[float] = 0
    extent: Optional[float] = 90
    stroke: Optional[int] = 1
    fill: Optional[int] = 0
    points: Optional[List[float]] = None
    roundedRect: Optional[Dict[str, float]] = None
    strokeColor: Optional[Any] = None
    fillColor: Optional[Any] = None
    lineWidth: Optional[float] = None
    dashArray: Optional[List[float]] = None


class ImageOperation(BaseModel):
    imageBase64: str
    x: float = 0
    y: float = 0
    width: Optional[float] = None
    height: Optional[float] = None
    mask: Optional[Any] = None
    preserveAspectRatio: Optional[bool] = False
    anchor: Optional[str] = None
    anchorAtXY: Optional[bool] = False


class TransformOperation(BaseModel):
    op: str
    dx: Optional[float] = 0
    dy: Optional[float] = 0
    angle: Optional[float] = 0
    sx: Optional[float] = 1.0
    sy: Optional[float] = 1.0
    matrix: Optional[List[float]] = None
    x: Optional[float] = 0
    y: Optional[float] = 0


class ClipOperation(BaseModel):
    shape: str = "rect"
    x: Optional[float] = 0
    y: Optional[float] = 0
    width: Optional[float] = None
    height: Optional[float] = None
    radius: Optional[float] = None
    points: Optional[List[float]] = None
    pathOps: Optional[List[PathOperation]] = None


class AnnotationOperation(BaseModel):
    op: str
    x: float = 0
    y: float = 0
    width: float = 100
    height: float = 20
    url: Optional[str] = None
    destination: Optional[str] = None
    text: Optional[str] = None
    rect: Optional[List[float]] = None
    contents: Optional[str] = None
    title: Optional[str] = None
    color: Optional[Any] = None
    borderWidth: Optional[float] = None
    relative: Optional[bool] = False


class BookmarkOperation(BaseModel):
    text: str
    level: int = 0
    y: Optional[float] = None
    x: Optional[float] = 0
    fit: Optional[str] = "Fit"
    closed: Optional[bool] = False


class FormFieldOperation(BaseModel):
    fieldType: str
    name: str
    x: float = 0
    y: float = 0
    width: float = 100
    height: float = 20
    value: Optional[str] = None
    default: Optional[str] = None
    options: Optional[List[str]] = None
    tooltip: Optional[str] = None
    fontSize: Optional[float] = None
    fontName: Optional[str] = None
    fillColor: Optional[Any] = None
    textColor: Optional[Any] = None
    borderColor: Optional[Any] = None
    borderWidth: Optional[float] = None
    maxLength: Optional[int] = None
    multiline: Optional[bool] = False
    forceChange: Optional[bool] = False
    relative: Optional[bool] = False
    buttonStyle: Optional[str] = None
    checked: Optional[bool] = False


class BarcodeOperation(BaseModel):
    barcodeType: str
    value: str
    x: float = 0
    y: float = 0
    width: Optional[float] = None
    height: Optional[float] = None
    barWidth: Optional[float] = None
    barHeight: Optional[float] = None
    humanReadable: Optional[bool] = True
    quiet: Optional[bool] = True
    checksum: Optional[int] = None


class GradientOperation(BaseModel):
    gradientType: str = "linear"
    x: float = 0
    y: float = 0
    width: float = 100
    height: float = 100
    colors: List[Any] = []
    positions: Optional[List[float]] = None
    x1: Optional[float] = None
    y1: Optional[float] = None
    x2: Optional[float] = None
    y2: Optional[float] = None
    r1: Optional[float] = None
    r2: Optional[float] = None
    extend: Optional[bool] = True


class WatermarkConfig(BaseModel):
    text: str
    font: Optional[str] = "Helvetica"
    fontSize: Optional[float] = 60
    color: Optional[Any] = None
    alpha: Optional[float] = 0.1
    angle: Optional[float] = 45
    x: Optional[float] = None
    y: Optional[float] = None


class HeaderFooterConfig(BaseModel):
    left: Optional[str] = None
    center: Optional[str] = None
    right: Optional[str] = None
    font: Optional[str] = "Helvetica"
    fontSize: Optional[float] = 9
    color: Optional[Any] = None
    lineColor: Optional[Any] = None
    lineWidth: Optional[float] = 0.5
    showLine: Optional[bool] = True
    marginTop: Optional[float] = None
    marginBottom: Optional[float] = None
    includePageNumber: Optional[bool] = True
    pageNumberFormat: Optional[str] = "Page {page} of {total}"


class TableCellStyle(BaseModel):
    command: str
    start: Optional[List[int]] = None
    end: Optional[List[int]] = None
    value: Optional[Any] = None
    values: Optional[List[Any]] = None


class TableConfig(BaseModel):
    data: List[List[Any]]
    colWidths: Optional[List[Optional[float]]] = None
    rowHeights: Optional[List[Optional[float]]] = None
    style: Optional[List[TableCellStyle]] = None
    hAlign: Optional[str] = "CENTER"
    vAlign: Optional[str] = None
    repeatRows: Optional[int] = 0
    splitByRow: Optional[bool] = True
    splitInRow: Optional[bool] = False
    spaceBefore: Optional[float] = None
    spaceAfter: Optional[float] = None


class ParagraphConfig(BaseModel):
    text: str
    styleName: Optional[str] = "Normal"
    customStyle: Optional[Dict[str, Any]] = None
    bulletText: Optional[str] = None


class SpacerConfig(BaseModel):
    width: float = 0
    height: float = 12


class ListFlowableConfig(BaseModel):
    items: List[Any]
    bulletType: Optional[str] = "bullet"
    start: Optional[Any] = None
    bulletFontName: Optional[str] = None
    bulletFontSize: Optional[float] = None
    bulletOffsetY: Optional[float] = None
    bulletDedent: Optional[float] = None
    bulletDir: Optional[str] = None
    bulletFormat: Optional[str] = None
    leftIndent: Optional[float] = None
    spaceBefore: Optional[float] = None
    spaceAfter: Optional[float] = None


class HRFlowableConfig(BaseModel):
    width: Optional[str] = "100%"
    thickness: Optional[float] = 1
    color: Optional[Any] = None
    spaceBefore: Optional[float] = 1
    spaceAfter: Optional[float] = 1
    hAlign: Optional[str] = "CENTER"
    dashArray: Optional[List[float]] = None


class ChartDataSeries(BaseModel):
    data: List[Any]
    name: Optional[str] = None
    color: Optional[Any] = None
    strokeColor: Optional[Any] = None
    strokeWidth: Optional[float] = None
    symbol: Optional[str] = None


class ChartConfig(BaseModel):
    chartType: str
    x: float = 0
    y: float = 0
    width: float = 400
    height: float = 200
    drawingWidth: Optional[float] = None
    drawingHeight: Optional[float] = None
    data: Optional[List[ChartDataSeries]] = None
    categoryNames: Optional[List[str]] = None
    title: Optional[str] = None
    titleFontName: Optional[str] = None
    titleFontSize: Optional[float] = None
    valueAxis: Optional[Dict[str, Any]] = None
    categoryAxis: Optional[Dict[str, Any]] = None
    legend: Optional[Dict[str, Any]] = None
    barWidth: Optional[float] = None
    barSpacing: Optional[float] = None
    groupSpacing: Optional[float] = None
    pieLabels: Optional[Dict[str, Any]] = None
    pieStartAngle: Optional[float] = None
    pieDirection: Optional[str] = None
    slices: Optional[Dict[str, Any]] = None
    style: Optional[str] = None
    background: Optional[Any] = None


class DrawingShapeConfig(BaseModel):
    shape: str
    x: Optional[float] = 0
    y: Optional[float] = 0
    width: Optional[float] = None
    height: Optional[float] = None
    radius: Optional[float] = None
    x1: Optional[float] = None
    y1: Optional[float] = None
    x2: Optional[float] = None
    y2: Optional[float] = None
    points: Optional[List[float]] = None
    text: Optional[str] = None
    fontSize: Optional[float] = None
    fontName: Optional[str] = None
    fillColor: Optional[Any] = None
    strokeColor: Optional[Any] = None
    strokeWidth: Optional[float] = None
    rx: Optional[float] = None
    ry: Optional[float] = None
    startAngle: Optional[float] = None
    endAngle: Optional[float] = None
    angle1: Optional[float] = None
    angle2: Optional[float] = None
    textAnchor: Optional[str] = None
    fillOpacity: Optional[float] = None
    strokeOpacity: Optional[float] = None


class DrawingConfig(BaseModel):
    width: float = 400
    height: float = 200
    shapes: Optional[List[DrawingShapeConfig]] = None
    x: Optional[float] = 0
    y: Optional[float] = 0
    background: Optional[Any] = None


class FlowableItem(BaseModel):
    type: str
    paragraph: Optional[ParagraphConfig] = None
    spacer: Optional[SpacerConfig] = None
    table: Optional[TableConfig] = None
    image: Optional[ImageOperation] = None
    pageBreak: Optional[bool] = None
    condPageBreak: Optional[Dict[str, float]] = None
    keepTogether: Optional[List["FlowableItem"]] = None
    hr: Optional[HRFlowableConfig] = None
    listFlowable: Optional[ListFlowableConfig] = None
    chart: Optional[ChartConfig] = None
    drawing: Optional[DrawingConfig] = None
    toc: Optional[Dict[str, Any]] = None
    nextTemplate: Optional[str] = None
    frameBreak: Optional[bool] = None
    barcode: Optional[BarcodeOperation] = None
    custom: Optional[Dict[str, Any]] = None


class FrameConfig(BaseModel):
    id: Optional[str] = None
    x: float = 0
    y: float = 0
    width: float = 0
    height: float = 0
    leftPadding: Optional[float] = 6
    rightPadding: Optional[float] = 6
    topPadding: Optional[float] = 6
    bottomPadding: Optional[float] = 6
    showBoundary: Optional[bool] = False


class PageTemplateConfig(BaseModel):
    id: str
    frames: List[FrameConfig]
    pagesize: Optional[str] = None
    orientation: Optional[str] = "portrait"
    background: Optional[Any] = None
    watermark: Optional[WatermarkConfig] = None


class MetadataConfig(BaseModel):
    title: Optional[str] = None
    author: Optional[str] = None
    subject: Optional[str] = None
    creator: Optional[str] = None
    producer: Optional[str] = None
    keywords: Optional[List[str]] = None
    encrypted: Optional[bool] = False
    userPassword: Optional[str] = None
    ownerPassword: Optional[str] = None
    permissions: Optional[int] = None


class PageConfig(BaseModel):
    pagesize: Optional[str] = "A4"
    orientation: Optional[str] = "portrait"
    customWidth: Optional[float] = None
    customHeight: Optional[float] = None
    unit: Optional[str] = "pt"
    stateOps: Optional[List[StrokeState]] = None
    textOps: Optional[List[TextOperation]] = None
    shapeOps: Optional[List[ShapeOperation]] = None
    pathOps: Optional[List[PathOperation]] = None
    imageOps: Optional[List[ImageOperation]] = None
    transformOps: Optional[List[TransformOperation]] = None
    clipOps: Optional[List[ClipOperation]] = None
    annotationOps: Optional[List[AnnotationOperation]] = None
    bookmarkOps: Optional[List[BookmarkOperation]] = None
    formFieldOps: Optional[List[FormFieldOperation]] = None
    barcodeOps: Optional[List[BarcodeOperation]] = None
    gradientOps: Optional[List[GradientOperation]] = None
    watermark: Optional[WatermarkConfig] = None
    header: Optional[HeaderFooterConfig] = None
    footer: Optional[HeaderFooterConfig] = None
    background: Optional[Any] = None
    operations: Optional[List[Dict[str, Any]]] = None


class CanvasGenerationRequest(BaseModel):
    content: Optional[str] = None
    pages: List[PageConfig]
    metadata: Optional[MetadataConfig] = None
    fonts: Optional[List[FontRegistration]] = None
    unit: Optional[str] = "pt"
    compressLevel: Optional[int] = None
    invariant: Optional[int] = None
    verbosity: Optional[int] = None
    encrypt: Optional[Dict[str, Any]] = None
    pagesize: Optional[str] = "A4"
    orientation: Optional[str] = "portrait"


class PlatypusGenerationRequest(BaseModel):
    content: Optional[str] = None
    flowables: List[FlowableItem]
    metadata: Optional[MetadataConfig] = None
    fonts: Optional[List[FontRegistration]] = None
    pagesize: Optional[str] = "A4"
    orientation: Optional[str] = "portrait"
    customWidth: Optional[float] = None
    customHeight: Optional[float] = None
    unit: Optional[str] = "pt"
    topMargin: Optional[float] = 72
    bottomMargin: Optional[float] = 72
    leftMargin: Optional[float] = 72
    rightMargin: Optional[float] = 72
    pageTemplates: Optional[List[PageTemplateConfig]] = None
    watermark: Optional[WatermarkConfig] = None
    header: Optional[HeaderFooterConfig] = None
    footer: Optional[HeaderFooterConfig] = None
    styles: Optional[Dict[str, Dict[str, Any]]] = None


class GenerationResponse(BaseModel):
    success: bool
    pageCount: Optional[int] = None
    content: Optional[str] = None
    message: Optional[str] = None


class RootResponse(BaseModel):
    success: bool
    message: str
    endpoints: Dict[str, str]


class CapabilitiesResponse(BaseModel):
    success: bool
    pagesizes: List[str]
    units: List[str]
    alignments: List[str]
    standardFonts: List[str]
    colors: List[str]
    chartTypes: List[str]
    barcodeTypes: List[str]
    formFieldTypes: List[str]
    annotationTypes: List[str]
    flowableTypes: List[str]
    shapeOperations: List[str]
    textOperations: List[str]
    transformOperations: List[str]
    pathOperations: List[str]
    gradientTypes: List[str]


def register_fonts(fonts: Optional[List[FontRegistration]]):
    if not fonts:
        return
    for font_reg in fonts:
        try:
            font_bytes = base64.b64decode(font_reg.fileBase64, validate=True)
            font_stream = io.BytesIO(font_bytes)
            tt_font = TTFont(font_reg.name, font_stream)
            pdfmetrics.registerFont(tt_font)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to register font '{font_reg.name}': {str(e)}")


def apply_state(c: canvas.Canvas, state: StrokeState):
    if state.strokeColor is not None:
        c.setStrokeColor(resolve_color(state.strokeColor))
    if state.fillColor is not None:
        c.setFillColor(resolve_color(state.fillColor))
    if state.lineWidth is not None:
        c.setLineWidth(state.lineWidth)
    if state.lineCap is not None:
        c.setLineCap(state.lineCap)
    if state.lineJoin is not None:
        c.setLineJoin(state.lineJoin)
    if state.dashArray is not None:
        c.setDash(state.dashArray, state.dashPhase or 0)


def apply_text_operations(c: canvas.Canvas, ops: List[TextOperation]):
    for op in ops:
        if op.font and op.fontSize:
            c.setFont(op.font, op.fontSize)
        elif op.font:
            c.setFont(op.font, 12)
        elif op.fontSize:
            current_font = c._fontname
            c.setFont(current_font, op.fontSize)
        if op.fillColor is not None:
            c.setFillColor(resolve_color(op.fillColor))
        if op.strokeColor is not None:
            c.setStrokeColor(resolve_color(op.strokeColor))
        if op.charSpace is not None:
            c.setCharSpace(op.charSpace)
        if op.wordSpace is not None:
            c.setWordSpace(op.wordSpace)
        if op.rise is not None:
            c.setRise(op.rise)
        if op.leading is not None:
            c.setLeading(op.leading)
        if op.renderMode is not None:
            c.setRenderMode(op.renderMode)

        if op.op == "drawString":
            c.drawString(op.x, op.y, op.text or "")
        elif op.op == "drawRightString":
            c.drawRightString(op.x, op.y, op.text or "")
        elif op.op == "drawCentredString" or op.op == "drawCenteredString":
            c.drawCentredString(op.x, op.y, op.text or "")
        elif op.op == "drawAlignedString":
            c.drawAlignedString(op.x, op.y, op.text or "", op.pivot or ".")
        elif op.op == "drawText":
            text_obj = c.beginText(op.x, op.y)
            if op.font and op.fontSize:
                text_obj.setFont(op.font, op.fontSize)
            if op.fillColor is not None:
                text_obj.setFillColor(resolve_color(op.fillColor))
            if op.charSpace is not None:
                text_obj.setCharSpace(op.charSpace)
            if op.wordSpace is not None:
                text_obj.setWordSpace(op.wordSpace)
            if op.rise is not None:
                text_obj.setRise(op.rise)
            if op.leading is not None:
                text_obj.setLeading(op.leading)
            if op.lines:
                for line in op.lines:
                    text_obj.textLine(line)
            elif op.text:
                for line in op.text.split("\n"):
                    text_obj.textLine(line)
            c.drawText(text_obj)
        elif op.op == "textObject":
            text_obj = c.beginText(op.x, op.y)
            if op.font and op.fontSize:
                text_obj.setFont(op.font, op.fontSize)
            if op.fillColor is not None:
                text_obj.setFillColor(resolve_color(op.fillColor))
            if op.strokeColor is not None:
                text_obj.setStrokeColor(resolve_color(op.strokeColor))
            if op.charSpace is not None:
                text_obj.setCharSpace(op.charSpace)
            if op.wordSpace is not None:
                text_obj.setWordSpace(op.wordSpace)
            if op.rise is not None:
                text_obj.setRise(op.rise)
            if op.leading is not None:
                text_obj.setLeading(op.leading)
            if op.renderMode is not None:
                text_obj.setRenderMode(op.renderMode)
            if op.lines:
                for line in op.lines:
                    text_obj.textLine(line)
            elif op.text:
                for line in op.text.split("\n"):
                    text_obj.textLine(line)
            c.drawText(text_obj)
        elif op.op == "rotatedString":
            c.saveState()
            c.translate(op.x, op.y)
            c.rotate(op.angle or 0)
            c.drawString(0, 0, op.text or "")
            c.restoreState()
        elif op.op == "stringWidth":
            pass
        elif op.op == "setFont":
            c.setFont(op.font or "Helvetica", op.fontSize or 12)


def apply_shape_operations(c: canvas.Canvas, ops: List[ShapeOperation]):
    for op in ops:
        c.saveState()
        if op.strokeColor is not None:
            c.setStrokeColor(resolve_color(op.strokeColor))
        if op.fillColor is not None:
            c.setFillColor(resolve_color(op.fillColor))
        if op.lineWidth is not None:
            c.setLineWidth(op.lineWidth)
        if op.dashArray is not None:
            c.setDash(op.dashArray)

        if op.op == "rect":
            c.rect(op.x, op.y, op.width or 0, op.height or 0, stroke=op.stroke, fill=op.fill)
        elif op.op == "roundRect":
            rd = op.roundedRect or {}
            c.roundRect(op.x, op.y, op.width or 0, op.height or 0,
                        rd.get("radius", op.radius or 0),
                        stroke=op.stroke, fill=op.fill)
        elif op.op == "circle":
            c.circle(op.x, op.y, op.radius or 0, stroke=op.stroke, fill=op.fill)
        elif op.op == "ellipse":
            c.ellipse(op.x, op.y, op.x1 or (op.x + (op.width or 0)),
                       op.y1 or (op.y + (op.height or 0)),
                       stroke=op.stroke, fill=op.fill)
        elif op.op == "wedge":
            c.wedge(op.x, op.y, op.x1 or (op.x + (op.width or 0)),
                     op.y1 or (op.y + (op.height or 0)),
                     op.startAng, op.extent,
                     stroke=op.stroke, fill=op.fill)
        elif op.op == "line":
            c.line(op.x, op.y, op.x1 or 0, op.y1 or 0)
        elif op.op == "lines":
            if op.points and len(op.points) >= 4:
                line_list = []
                for i in range(0, len(op.points) - 3, 4):
                    line_list.append((op.points[i], op.points[i+1], op.points[i+2], op.points[i+3]))
                c.lines(line_list)
        elif op.op == "grid":
            if op.points and len(op.points) >= 2:
                xs = op.points[:len(op.points)//2]
                ys = op.points[len(op.points)//2:]
                c.grid(xs, ys)
        elif op.op == "bezier":
            c.bezier(op.x, op.y, op.x1 or 0, op.y1 or 0, op.x2 or 0, op.y2 or 0,
                      getattr(op, 'x3', None) or 0, getattr(op, 'y3', None) or 0)
        elif op.op == "arc":
            c.arc(op.x, op.y, op.x1 or (op.x + (op.width or 0)),
                   op.y1 or (op.y + (op.height or 0)),
                   op.startAng, op.extent)
        elif op.op == "polygon":
            if op.points:
                point_pairs = [(op.points[i], op.points[i+1]) for i in range(0, len(op.points)-1, 2)]
                if point_pairs:
                    p = c.beginPath()
                    p.moveTo(point_pairs[0][0], point_pairs[0][1])
                    for px, py in point_pairs[1:]:
                        p.lineTo(px, py)
                    p.close()
                    c.drawPath(p, stroke=op.stroke, fill=op.fill)
        elif op.op == "crossHatch":
            if op.width and op.height:
                c.rect(op.x, op.y, op.width, op.height, stroke=op.stroke, fill=op.fill)
        c.restoreState()


def apply_path_operations(c: canvas.Canvas, ops: List[PathOperation]):
    p = c.beginPath()
    for op in ops:
        if op.op == "moveTo":
            p.moveTo(op.x or 0, op.y or 0)
        elif op.op == "lineTo":
            p.lineTo(op.x or 0, op.y or 0)
        elif op.op == "curveTo":
            p.curveTo(op.x1 or 0, op.y1 or 0, op.x2 or 0, op.y2 or 0, op.x or 0, op.y or 0)
        elif op.op == "arc":
            p.arc(op.x or 0, op.y or 0, op.x1 or 0, op.y1 or 0,
                  op.startAng or 0, op.extent or 90)
        elif op.op == "arcTo":
            p.arcTo(op.x or 0, op.y or 0, op.x1 or 0, op.y1 or 0,
                    op.startAng or 0, op.extent or 90)
        elif op.op == "rect":
            p.rect(op.x or 0, op.y or 0, op.width or 0, op.height or 0)
        elif op.op == "ellipse":
            p.ellipse(op.x or 0, op.y or 0, op.width or 0, op.height or 0)
        elif op.op == "circle":
            p.circle(op.x or 0, op.y or 0, op.radius or 0)
        elif op.op == "close":
            p.close()
        elif op.op == "draw":
            c.drawPath(p, stroke=op.stroke, fill=op.fill)
            p = c.beginPath()
        elif op.op == "clip":
            c.clipPath(p, stroke=op.stroke, fill=op.fill)
            p = c.beginPath()


def apply_image_operations(c: canvas.Canvas, ops: List[ImageOperation]):
    for op in ops:
        try:
            img_bytes = base64.b64decode(op.imageBase64, validate=True)
            img_stream = io.BytesIO(img_bytes)
            kwargs = {}
            if op.width is not None:
                kwargs["width"] = op.width
            if op.height is not None:
                kwargs["height"] = op.height
            if op.mask is not None:
                kwargs["mask"] = op.mask
            if op.preserveAspectRatio:
                kwargs["preserveAspectRatio"] = op.preserveAspectRatio
            if op.anchor:
                kwargs["anchor"] = op.anchor
            if op.anchorAtXY:
                kwargs["anchorAtXY"] = op.anchorAtXY
            c.drawImage(img_stream, op.x, op.y, **kwargs)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Image operation failed: {str(e)}")


def apply_transform_operations(c: canvas.Canvas, ops: List[TransformOperation]):
    for op in ops:
        if op.op == "translate":
            c.translate(op.dx, op.dy)
        elif op.op == "rotate":
            c.rotate(op.angle)
        elif op.op == "scale":
            c.scale(op.sx, op.sy)
        elif op.op == "skew":
            c.skew(op.dx, op.dy)
        elif op.op == "transform":
            if op.matrix and len(op.matrix) == 6:
                c.transform(*op.matrix)
        elif op.op == "saveState":
            c.saveState()
        elif op.op == "restoreState":
            c.restoreState()


def apply_clip_operations(c: canvas.Canvas, ops: List[ClipOperation]):
    for op in ops:
        p = c.beginPath()
        if op.shape == "rect":
            p.rect(op.x or 0, op.y or 0, op.width or 0, op.height or 0)
        elif op.shape == "circle":
            p.circle(op.x or 0, op.y or 0, op.radius or 0)
        elif op.shape == "polygon":
            if op.points and len(op.points) >= 4:
                p.moveTo(op.points[0], op.points[1])
                for i in range(2, len(op.points) - 1, 2):
                    p.lineTo(op.points[i], op.points[i+1])
                p.close()
        elif op.shape == "path":
            if op.pathOps:
                for pop in op.pathOps:
                    if pop.op == "moveTo":
                        p.moveTo(pop.x or 0, pop.y or 0)
                    elif pop.op == "lineTo":
                        p.lineTo(pop.x or 0, pop.y or 0)
                    elif pop.op == "curveTo":
                        p.curveTo(pop.x1 or 0, pop.y1 or 0, pop.x2 or 0, pop.y2 or 0, pop.x or 0, pop.y or 0)
                    elif pop.op == "close":
                        p.close()
        c.clipPath(p, stroke=0, fill=0)


def apply_annotation_operations(c: canvas.Canvas, ops: List[AnnotationOperation]):
    for op in ops:
        rect = op.rect or [op.x, op.y, op.x + op.width, op.y + op.height]
        if op.op == "linkURL":
            c.linkURL(op.url or "", tuple(rect), relative=op.relative or False)
        elif op.op == "linkRect":
            c.linkRect(op.text or "", op.destination or "", tuple(rect), relative=op.relative or False)
        elif op.op == "bookmarkPage":
            c.bookmarkPage(op.text or "", fit=op.destination or "Fit")
        elif op.op == "bookmarkHorizontalAbsolute":
            c.bookmarkHorizontalAbsolute(op.text or "", op.y or 0)
        elif op.op == "addOutlineEntry":
            c.addOutlineEntry(op.text or "", op.destination or op.text or "")
        elif op.op == "textAnnotation":
            c.textAnnotation(op.contents or op.text or "", tuple(rect), op.title or "")
        elif op.op == "highlightAnnotation":
            c.highlightAnnotation(tuple(rect), op.contents or "", color=resolve_color(op.color) if op.color else None)
        elif op.op == "linkAbsolute":
            c.linkAbsolute(op.text or "", op.destination or "", tuple(rect))


def apply_bookmark_operations(c: canvas.Canvas, ops: List[BookmarkOperation]):
    for op in ops:
        key = op.text.replace(" ", "_")
        c.bookmarkHorizontalAbsolute(key, op.y or 0)
        c.addOutlineEntry(op.text, key, level=op.level, closed=op.closed or False)


def apply_form_field_operations(c: canvas.Canvas, ops: List[FormFieldOperation]):
    form = c.acroForm
    for op in ops:
        common = {
            "name": op.name,
            "x": op.x,
            "y": op.y,
            "width": op.width,
            "height": op.height,
            "tooltip": op.tooltip or "",
        }
        if op.fontSize:
            common["fontSize"] = op.fontSize
        if op.fontName:
            common["fontName"] = op.fontName
        if op.fillColor is not None:
            common["fillColor"] = resolve_color(op.fillColor)
        if op.textColor is not None:
            common["textColor"] = resolve_color(op.textColor)
        if op.borderColor is not None:
            common["borderColor"] = resolve_color(op.borderColor)
        if op.borderWidth is not None:
            common["borderWidth"] = op.borderWidth

        if op.fieldType == "textfield":
            extra = {}
            if op.value:
                extra["value"] = op.value
            if op.default:
                extra["default"] = op.default
            if op.maxLength:
                extra["maxlen"] = op.maxLength
            if op.multiline:
                extra["fieldFlags"] = "multiline"
            form.textfield(**common, **extra)
        elif op.fieldType == "checkbox":
            extra = {}
            if op.checked:
                extra["checked"] = op.checked
            if op.buttonStyle:
                extra["buttonStyle"] = op.buttonStyle
            form.checkbox(**common, **extra)
        elif op.fieldType == "radio":
            extra = {}
            if op.value:
                extra["value"] = op.value
            form.radio(**common, **extra)
        elif op.fieldType == "choice" or op.fieldType == "listbox":
            extra = {}
            if op.options:
                extra["options"] = op.options
            if op.value:
                extra["value"] = op.value
            form.listbox(**common, **extra)
        elif op.fieldType == "dropdown":
            extra = {}
            if op.options:
                extra["options"] = op.options
            if op.value:
                extra["value"] = op.value
            form.choice(**common, **extra)
        elif op.fieldType == "button":
            extra = {}
            if op.value:
                extra["value"] = op.value
            if op.buttonStyle:
                extra["buttonStyle"] = op.buttonStyle
            form.pushbutton(**common, **extra)


def apply_barcode_operations(c: canvas.Canvas, ops: List[BarcodeOperation]):
    for op in ops:
        barcode_obj = None
        if op.barcodeType == "Code128":
            kwargs = {}
            if op.barWidth:
                kwargs["barWidth"] = op.barWidth
            if op.barHeight:
                kwargs["barHeight"] = op.barHeight
            kwargs["humanReadable"] = op.humanReadable if op.humanReadable is not None else True
            kwargs["quiet"] = op.quiet if op.quiet is not None else True
            barcode_obj = code128.Code128(op.value, **kwargs)
        elif op.barcodeType == "Code39":
            kwargs = {}
            if op.barWidth:
                kwargs["barWidth"] = op.barWidth
            if op.barHeight:
                kwargs["barHeight"] = op.barHeight
            kwargs["humanReadable"] = op.humanReadable if op.humanReadable is not None else True
            kwargs["quiet"] = op.quiet if op.quiet is not None else True
            if op.checksum is not None:
                kwargs["checksum"] = op.checksum
            barcode_obj = code39.Standard39(op.value, **kwargs)
        elif op.barcodeType == "EAN13":
            kwargs = {}
            if op.barWidth:
                kwargs["barWidth"] = op.barWidth
            if op.barHeight:
                kwargs["barHeight"] = op.barHeight
            kwargs["humanReadable"] = op.humanReadable if op.humanReadable is not None else True
            kwargs["quiet"] = op.quiet if op.quiet is not None else True
            barcode_obj = eanbc.Ean13BarcodeWidget(op.value)
            d = Drawing(op.width or 200, op.height or 100)
            d.add(barcode_obj)
            renderPDF.draw(d, c, op.x, op.y)
            continue
        elif op.barcodeType == "EAN8":
            barcode_obj = eanbc.Ean8BarcodeWidget(op.value)
            d = Drawing(op.width or 200, op.height or 100)
            d.add(barcode_obj)
            renderPDF.draw(d, c, op.x, op.y)
            continue
        elif op.barcodeType == "QR" or op.barcodeType == "QRCode":
            qr_widget = qr.QrCodeWidget(op.value)
            if op.barWidth:
                qr_widget.barWidth = op.barWidth
            if op.barHeight:
                qr_widget.barHeight = op.barHeight
            bounds = qr_widget.getBounds()
            qr_width = bounds[2] - bounds[0]
            qr_height = bounds[3] - bounds[1]
            d = Drawing(op.width or qr_width, op.height or qr_height)
            d.add(qr_widget)
            renderPDF.draw(d, c, op.x, op.y)
            continue
        elif op.barcodeType == "USPS_4State":
            barcode_obj = usps.USPS_4State(op.value, op.value)
        elif op.barcodeType == "FIM":
            barcode_obj = usps.FIM(op.value)
        elif op.barcodeType == "POSTNET":
            barcode_obj = usps.POSTNET(op.value)

        if barcode_obj:
            barcode_obj.drawOn(c, op.x, op.y)


def apply_gradient_operations(c: canvas.Canvas, ops: List[GradientOperation]):
    for op in ops:
        gradient_colors = [resolve_color(clr) for clr in op.colors] if op.colors else [colors.white, colors.black]
        if op.gradientType == "linear":
            c.saveState()
            p = c.beginPath()
            p.rect(op.x, op.y, op.width, op.height)
            c.clipPath(p, stroke=0, fill=0)
            c.linearGradient(
                op.x1 if op.x1 is not None else op.x,
                op.y1 if op.y1 is not None else op.y,
                op.x2 if op.x2 is not None else op.x + op.width,
                op.y2 if op.y2 is not None else op.y + op.height,
                gradient_colors,
                op.positions,
                op.extend if op.extend is not None else True,
            )
            c.restoreState()
        elif op.gradientType == "radial":
            c.saveState()
            p = c.beginPath()
            p.rect(op.x, op.y, op.width, op.height)
            c.clipPath(p, stroke=0, fill=0)
            cx = op.x1 if op.x1 is not None else op.x + op.width / 2
            cy = op.y1 if op.y1 is not None else op.y + op.height / 2
            c.radialGradient(
                cx, cy,
                op.r2 if op.r2 is not None else max(op.width, op.height) / 2,
                gradient_colors,
                op.positions,
                op.extend if op.extend is not None else True,
            )
            c.restoreState()


def apply_watermark(c: canvas.Canvas, wm: WatermarkConfig, page_width: float, page_height: float):
    c.saveState()
    c.setFillColor(resolve_color(wm.color) if wm.color else colors.Color(0.5, 0.5, 0.5))
    c.setFillAlpha(wm.alpha if wm.alpha is not None else 0.1)
    c.setFont(wm.font or "Helvetica", wm.fontSize or 60)
    x = wm.x if wm.x is not None else page_width / 2
    y = wm.y if wm.y is not None else page_height / 2
    c.translate(x, y)
    c.rotate(wm.angle if wm.angle is not None else 45)
    c.drawCentredString(0, 0, wm.text)
    c.restoreState()


def apply_header_footer(c: canvas.Canvas, config: HeaderFooterConfig, page_width: float,
                         page_height: float, is_header: bool, page_num: int, total_pages: int):
    c.saveState()
    font = config.font or "Helvetica"
    font_size = config.fontSize or 9
    c.setFont(font, font_size)
    if config.color:
        c.setFillColor(resolve_color(config.color))

    margin = 50

    if is_header:
        y_pos = page_height - (config.marginTop or 30)
        line_y = y_pos - font_size - 2
    else:
        y_pos = config.marginBottom or 20
        line_y = y_pos + font_size + 2

    def format_text(txt: Optional[str]) -> str:
        if not txt:
            return ""
        txt = txt.replace("{page}", str(page_num))
        txt = txt.replace("{total}", str(total_pages))
        return txt

    left_text = format_text(config.left)
    center_text = format_text(config.center)
    right_text = format_text(config.right)

    if config.includePageNumber and not any(
        "{page}" in (t or "") for t in [config.left, config.center, config.right]
    ):
        page_text = (config.pageNumberFormat or "Page {page} of {total}").replace(
            "{page}", str(page_num)
        ).replace("{total}", str(total_pages))
        if not center_text:
            center_text = page_text
        elif not right_text:
            right_text = page_text

    if left_text:
        c.drawString(margin, y_pos, left_text)
    if center_text:
        c.drawCentredString(page_width / 2, y_pos, center_text)
    if right_text:
        c.drawRightString(page_width - margin, y_pos, right_text)

    if config.showLine:
        if config.lineColor:
            c.setStrokeColor(resolve_color(config.lineColor))
        c.setLineWidth(config.lineWidth or 0.5)
        c.line(margin, line_y, page_width - margin, line_y)

    c.restoreState()


def apply_ordered_operations(c: canvas.Canvas, operations: List[Dict[str, Any]]):
    for operation in operations:
        op_type = operation.get("type", "")
        data = operation.get("data", {})

        if op_type == "saveState":
            c.saveState()
        elif op_type == "restoreState":
            c.restoreState()
        elif op_type == "state":
            apply_state(c, StrokeState(**data))
        elif op_type == "text":
            if isinstance(data, list):
                apply_text_operations(c, [TextOperation(**d) for d in data])
            else:
                apply_text_operations(c, [TextOperation(**data)])
        elif op_type == "shape":
            if isinstance(data, list):
                apply_shape_operations(c, [ShapeOperation(**d) for d in data])
            else:
                apply_shape_operations(c, [ShapeOperation(**data)])
        elif op_type == "path":
            if isinstance(data, list):
                apply_path_operations(c, [PathOperation(**d) for d in data])
            else:
                apply_path_operations(c, [PathOperation(**data)])
        elif op_type == "image":
            if isinstance(data, list):
                apply_image_operations(c, [ImageOperation(**d) for d in data])
            else:
                apply_image_operations(c, [ImageOperation(**data)])
        elif op_type == "transform":
            if isinstance(data, list):
                apply_transform_operations(c, [TransformOperation(**d) for d in data])
            else:
                apply_transform_operations(c, [TransformOperation(**data)])
        elif op_type == "clip":
            if isinstance(data, list):
                apply_clip_operations(c, [ClipOperation(**d) for d in data])
            else:
                apply_clip_operations(c, [ClipOperation(**data)])
        elif op_type == "annotation":
            if isinstance(data, list):
                apply_annotation_operations(c, [AnnotationOperation(**d) for d in data])
            else:
                apply_annotation_operations(c, [AnnotationOperation(**data)])
        elif op_type == "bookmark":
            if isinstance(data, list):
                apply_bookmark_operations(c, [BookmarkOperation(**d) for d in data])
            else:
                apply_bookmark_operations(c, [BookmarkOperation(**data)])
        elif op_type == "formField":
            if isinstance(data, list):
                apply_form_field_operations(c, [FormFieldOperation(**d) for d in data])
            else:
                apply_form_field_operations(c, [FormFieldOperation(**data)])
        elif op_type == "barcode":
            if isinstance(data, list):
                apply_barcode_operations(c, [BarcodeOperation(**d) for d in data])
            else:
                apply_barcode_operations(c, [BarcodeOperation(**data)])
        elif op_type == "gradient":
            if isinstance(data, list):
                apply_gradient_operations(c, [GradientOperation(**d) for d in data])
            else:
                apply_gradient_operations(c, [GradientOperation(**data)])
        elif op_type == "setFillAlpha":
            c.setFillAlpha(data.get("alpha", 1.0))
        elif op_type == "setStrokeAlpha":
            c.setStrokeAlpha(data.get("alpha", 1.0))
        elif op_type == "setFillOverprint":
            c.setFillOverprint(data.get("overprint", False))
        elif op_type == "setStrokeOverprint":
            c.setStrokeOverprint(data.get("overprint", False))
        elif op_type == "setOverprintMask":
            c.setOverprintMask(data.get("mask", 0))
        elif op_type == "setFillColor":
            c.setFillColor(resolve_color(data.get("color")))
        elif op_type == "setStrokeColor":
            c.setStrokeColor(resolve_color(data.get("color")))
        elif op_type == "setLineWidth":
            c.setLineWidth(data.get("width", 1))
        elif op_type == "setLineCap":
            c.setLineCap(data.get("cap", 0))
        elif op_type == "setLineJoin":
            c.setLineJoin(data.get("join", 0))
        elif op_type == "setMiterLimit":
            c.setMiterLimit(data.get("limit", 10))
        elif op_type == "setDash":
            c.setDash(data.get("array", []), data.get("phase", 0))
        elif op_type == "setFlatness":
            c.setFlatness(data.get("flatness", 0))
        elif op_type == "setPageSize":
            ps = data.get("pagesize", "A4")
            orient = data.get("orientation", "portrait")
            c.setPageSize(resolve_pagesize(ps, orient))
        elif op_type == "setPageRotation":
            c.setPageRotation(data.get("rotation", 0))
        elif op_type == "setPageDuration":
            c.setPageDuration(data.get("duration"))
        elif op_type == "setPageTransition":
            c.setPageTransition(
                effectname=data.get("effectname"),
                duration=data.get("duration", 1),
                direction=data.get("direction", 0),
                dimension=data.get("dimension", "H"),
                motion=data.get("motion", "I"),
            )
        elif op_type == "addPageLabel":
            c.addPageLabel(
                data.get("pageNum", 0),
                data.get("style"),
                data.get("prefix"),
                data.get("start"),
            )


def build_table_style_commands(style_configs: List[TableCellStyle]) -> List:
    commands = []
    for sc in style_configs:
        start = tuple(sc.start) if sc.start else (0, 0)
        end = tuple(sc.end) if sc.end else (-1, -1)
        cmd = sc.command

        if cmd in ("TEXTCOLOR", "BACKGROUND", "ROWBACKGROUNDS", "COLBACKGROUNDS",
                    "LINEBELOW", "LINEABOVE", "LINEBEFORE", "LINEAFTER",
                    "INNERGRID", "BOX", "OUTLINE", "GRID"):
            if cmd in ("ROWBACKGROUNDS", "COLBACKGROUNDS"):
                resolved_colors = [resolve_color(c) for c in (sc.values or [])]
                commands.append((cmd, start, end, resolved_colors))
            elif cmd in ("TEXTCOLOR", "BACKGROUND"):
                commands.append((cmd, start, end, resolve_color(sc.value)))
            elif cmd in ("LINEBELOW", "LINEABOVE", "LINEBEFORE", "LINEAFTER",
                          "INNERGRID", "BOX", "OUTLINE", "GRID"):
                vals = sc.values or []
                if len(vals) >= 2:
                    commands.append((cmd, start, end, vals[0], resolve_color(vals[1])))
                elif sc.value is not None:
                    commands.append((cmd, start, end, 1, resolve_color(sc.value)))
                else:
                    commands.append((cmd, start, end, 0.5, colors.black))
        elif cmd in ("ALIGN", "VALIGN"):
            commands.append((cmd, start, end, sc.value or "CENTER"))
        elif cmd in ("FONTNAME", "FONTSIZE", "LEADING", "LEFTPADDING", "RIGHTPADDING",
                      "TOPPADDING", "BOTTOMPADDING"):
            commands.append((cmd, start, end, sc.value))
        elif cmd == "SPAN":
            commands.append((cmd, start, end))
        elif cmd == "NOSPLIT":
            commands.append((cmd, start, end))
        elif cmd in ("ROUNDEDCORNERS",):
            commands.append((cmd, sc.values or []))
        else:
            if sc.values:
                commands.append(tuple([cmd, start, end] + sc.values))
            elif sc.value is not None:
                commands.append((cmd, start, end, sc.value))
            else:
                commands.append((cmd, start, end))
    return commands


def build_paragraph_style(name: str, custom: Dict[str, Any], stylesheet) -> ParagraphStyle:
    parent = stylesheet["Normal"]
    parent_name = custom.pop("parent", None)
    if parent_name and parent_name in stylesheet:
        parent = stylesheet[parent_name]

    style_kwargs = {"parent": parent}

    alignment = custom.pop("alignment", None)
    if alignment:
        style_kwargs["alignment"] = ALIGNMENT_MAP.get(alignment.upper(), TA_LEFT)

    text_color = custom.pop("textColor", None)
    if text_color:
        style_kwargs["textColor"] = resolve_color(text_color)

    back_color = custom.pop("backColor", None)
    if back_color:
        style_kwargs["backColor"] = resolve_color(back_color)

    border_color = custom.pop("borderColor", None)
    if border_color:
        style_kwargs["borderColor"] = resolve_color(border_color)

    for key in ("fontName", "fontSize", "leading", "leftIndent", "rightIndent",
                "firstLineIndent", "spaceBefore", "spaceAfter", "bulletFontName",
                "bulletFontSize", "bulletIndent", "borderWidth", "borderPadding",
                "borderRadius", "wordWrap", "splitLongWords", "underlineProportion",
                "strikeWidth", "underlineWidth", "justifyLastLine",
                "justifyBreaks", "endDots"):
        if key in custom:
            style_kwargs[key] = custom.pop(key)

    for key in list(custom.keys()):
        style_kwargs[key] = custom.pop(key)

    return ParagraphStyle(name, **style_kwargs)


def build_chart_drawing(config: ChartConfig) -> Drawing:
    dw = config.drawingWidth or (config.width + 100)
    dh = config.drawingHeight or (config.height + 100)
    d = Drawing(dw, dh)

    if config.background:
        bg_color = resolve_color(config.background)
        d.add(Rect(0, 0, dw, dh, fillColor=bg_color, strokeColor=None))

    if config.chartType in ("verticalBar", "VerticalBarChart"):
        chart = VerticalBarChart()
        chart.x = config.x
        chart.y = config.y
        chart.width = config.width
        chart.height = config.height
        if config.data:
            chart.data = [series.data for series in config.data]
            for i, series in enumerate(config.data):
                if series.color:
                    chart.bars[i].fillColor = resolve_color(series.color)
                if series.strokeColor:
                    chart.bars[i].strokeColor = resolve_color(series.strokeColor)
        if config.categoryNames:
            chart.categoryAxis.categoryNames = config.categoryNames
        if config.barWidth:
            chart.barWidth = config.barWidth
        if config.barSpacing is not None:
            chart.barSpacing = config.barSpacing
        if config.groupSpacing is not None:
            chart.groupSpacing = config.groupSpacing
        if config.valueAxis:
            va = config.valueAxis
            if "valueMin" in va:
                chart.valueAxis.valueMin = va["valueMin"]
            if "valueMax" in va:
                chart.valueAxis.valueMax = va["valueMax"]
            if "valueStep" in va:
                chart.valueAxis.valueStep = va["valueStep"]
            if "labelTextFormat" in va:
                chart.valueAxis.labelTextFormat = va["labelTextFormat"]
            if "visible" in va:
                chart.valueAxis.visible = va["visible"]
            if "gridStrokeColor" in va:
                chart.valueAxis.gridStrokeColor = resolve_color(va["gridStrokeColor"])
            if "gridStrokeWidth" in va:
                chart.valueAxis.gridStrokeWidth = va["gridStrokeWidth"]
            if "visibleGrid" in va:
                chart.valueAxis.visibleGrid = va["visibleGrid"]
        if config.categoryAxis:
            ca = config.categoryAxis
            if "visible" in ca:
                chart.categoryAxis.visible = ca["visible"]
            if "visibleGrid" in ca:
                chart.categoryAxis.visibleGrid = ca["visibleGrid"]
            if "labelAngle" in ca:
                chart.categoryAxis.labels.angle = ca["labelAngle"]
            if "labelBoxAnchor" in ca:
                chart.categoryAxis.labels.boxAnchor = ca["labelBoxAnchor"]
            if "labelDx" in ca:
                chart.categoryAxis.labels.dx = ca["labelDx"]
            if "labelDy" in ca:
                chart.categoryAxis.labels.dy = ca["labelDy"]
        d.add(chart)

    elif config.chartType in ("horizontalBar", "HorizontalBarChart"):
        chart = HorizontalBarChart()
        chart.x = config.x
        chart.y = config.y
        chart.width = config.width
        chart.height = config.height
        if config.data:
            chart.data = [series.data for series in config.data]
            for i, series in enumerate(config.data):
                if series.color:
                    chart.bars[i].fillColor = resolve_color(series.color)
        if config.categoryNames:
            chart.categoryAxis.categoryNames = config.categoryNames
        if config.barWidth:
            chart.barWidth = config.barWidth
        if config.valueAxis:
            va = config.valueAxis
            if "valueMin" in va:
                chart.valueAxis.valueMin = va["valueMin"]
            if "valueMax" in va:
                chart.valueAxis.valueMax = va["valueMax"]
            if "valueStep" in va:
                chart.valueAxis.valueStep = va["valueStep"]
        d.add(chart)

    elif config.chartType in ("line", "lineChart", "HorizontalLineChart"):
        chart = HorizontalLineChart()
        chart.x = config.x
        chart.y = config.y
        chart.width = config.width
        chart.height = config.height
        if config.data:
            chart.data = [series.data for series in config.data]
            for i, series in enumerate(config.data):
                if series.color:
                    chart.lines[i].strokeColor = resolve_color(series.color)
                if series.strokeWidth:
                    chart.lines[i].strokeWidth = series.strokeWidth
                if series.symbol:
                    chart.lines[i].symbol = makeMarker(series.symbol)
        if config.categoryNames:
            chart.categoryAxis.categoryNames = config.categoryNames
        if config.valueAxis:
            va = config.valueAxis
            if "valueMin" in va:
                chart.valueAxis.valueMin = va["valueMin"]
            if "valueMax" in va:
                chart.valueAxis.valueMax = va["valueMax"]
            if "valueStep" in va:
                chart.valueAxis.valueStep = va["valueStep"]
            if "visibleGrid" in va:
                chart.valueAxis.visibleGrid = va["visibleGrid"]
            if "gridStrokeColor" in va:
                chart.valueAxis.gridStrokeColor = resolve_color(va["gridStrokeColor"])
        if config.categoryAxis:
            ca = config.categoryAxis
            if "visible" in ca:
                chart.categoryAxis.visible = ca["visible"]
            if "labelAngle" in ca:
                chart.categoryAxis.labels.angle = ca["labelAngle"]
        d.add(chart)

    elif config.chartType in ("pie", "pieChart", "Pie"):
        chart = Pie()
        chart.x = config.x
        chart.y = config.y
        chart.width = config.width
        chart.height = config.height
        if config.data and len(config.data) > 0:
            chart.data = config.data[0].data
        if config.categoryNames:
            chart.labels = config.categoryNames
        if config.pieStartAngle is not None:
            chart.startAngle = config.pieStartAngle
        if config.pieDirection:
            chart.direction = config.pieDirection
        if config.slices:
            for key, val in config.slices.items():
                try:
                    idx = int(key)
                    if "fillColor" in val:
                        chart.slices[idx].fillColor = resolve_color(val["fillColor"])
                    if "strokeColor" in val:
                        chart.slices[idx].strokeColor = resolve_color(val["strokeColor"])
                    if "strokeWidth" in val:
                        chart.slices[idx].strokeWidth = val["strokeWidth"]
                    if "popout" in val:
                        chart.slices[idx].popout = val["popout"]
                    if "fontName" in val:
                        chart.slices[idx].fontName = val["fontName"]
                    if "fontSize" in val:
                        chart.slices[idx].fontSize = val["fontSize"]
                    if "labelRadius" in val:
                        chart.slices[idx].labelRadius = val["labelRadius"]
                except (ValueError, IndexError):
                    pass
        if config.pieLabels:
            if "visible" in config.pieLabels:
                chart.labels = config.categoryNames if config.pieLabels["visible"] else None
        d.add(chart)

    if config.legend:
        legend = Legend()
        leg = config.legend
        legend.x = leg.get("x", config.x + config.width + 10)
        legend.y = leg.get("y", config.y + config.height)
        legend.alignment = leg.get("alignment", "right")
        if "columnMaximum" in leg:
            legend.columnMaximum = leg["columnMaximum"]
        if "dx" in leg:
            legend.dx = leg["dx"]
        if "dy" in leg:
            legend.dy = leg["dy"]
        if "deltax" in leg:
            legend.deltax = leg["deltax"]
        if "deltay" in leg:
            legend.deltay = leg["deltay"]
        if "fontName" in leg:
            legend.fontName = leg["fontName"]
        if "fontSize" in leg:
            legend.fontSize = leg["fontSize"]
        color_items = []
        if config.data:
            for i, series in enumerate(config.data):
                color = resolve_color(series.color) if series.color else colors.Color(0.2 * i, 0.3, 0.5 + 0.1 * i)
                name = series.name or f"Series {i+1}"
                color_items.append((color, name))
        legend.colorNamePairs = color_items
        d.add(legend)

    if config.title:
        title_font = config.titleFontName or "Helvetica-Bold"
        title_size = config.titleFontSize or 14
        title_str = String(
            dw / 2, dh - title_size - 5,
            config.title,
            fontName=title_font,
            fontSize=title_size,
            textAnchor="middle",
        )
        d.add(title_str)

    return d


def build_drawing(config: DrawingConfig) -> Drawing:
    d = Drawing(config.width, config.height)

    if config.background:
        bg_color = resolve_color(config.background)
        d.add(Rect(0, 0, config.width, config.height, fillColor=bg_color, strokeColor=None))

    if config.shapes:
        for shape_cfg in config.shapes:
            fill_c = resolve_color(shape_cfg.fillColor) if shape_cfg.fillColor else None
            stroke_c = resolve_color(shape_cfg.strokeColor) if shape_cfg.strokeColor else colors.black
            stroke_w = shape_cfg.strokeWidth if shape_cfg.strokeWidth is not None else 1

            if shape_cfg.shape == "rect":
                r = Rect(
                    shape_cfg.x or 0, shape_cfg.y or 0,
                    shape_cfg.width or 100, shape_cfg.height or 50,
                    fillColor=fill_c, strokeColor=stroke_c, strokeWidth=stroke_w,
                )
                if shape_cfg.rx is not None:
                    r.rx = shape_cfg.rx
                if shape_cfg.ry is not None:
                    r.ry = shape_cfg.ry
                if shape_cfg.fillOpacity is not None:
                    r.fillOpacity = shape_cfg.fillOpacity
                if shape_cfg.strokeOpacity is not None:
                    r.strokeOpacity = shape_cfg.strokeOpacity
                d.add(r)
            elif shape_cfg.shape == "circle":
                c = Circle(
                    shape_cfg.x or 0, shape_cfg.y or 0,
                    shape_cfg.radius or 25,
                    fillColor=fill_c, strokeColor=stroke_c, strokeWidth=stroke_w,
                )
                d.add(c)
            elif shape_cfg.shape == "ellipse":
                e = Ellipse(
                    shape_cfg.x or 0, shape_cfg.y or 0,
                    shape_cfg.rx or shape_cfg.width or 50,
                    shape_cfg.ry or shape_cfg.height or 25,
                    fillColor=fill_c, strokeColor=stroke_c, strokeWidth=stroke_w,
                )
                d.add(e)
            elif shape_cfg.shape == "line":
                l = Line(
                    shape_cfg.x or 0, shape_cfg.y or 0,
                    shape_cfg.x1 if shape_cfg.x1 is not None else (shape_cfg.x or 0) + (shape_cfg.width or 100),
                    shape_cfg.y1 if shape_cfg.y1 is not None else shape_cfg.y or 0,
                    strokeColor=stroke_c, strokeWidth=stroke_w,
                )
                d.add(l)
            elif shape_cfg.shape == "polygon":
                if shape_cfg.points:
                    p = Polygon(
                        shape_cfg.points,
                        fillColor=fill_c, strokeColor=stroke_c, strokeWidth=stroke_w,
                    )
                    d.add(p)
            elif shape_cfg.shape == "polyline":
                if shape_cfg.points:
                    pl = PolyLine(
                        shape_cfg.points,
                        strokeColor=stroke_c, strokeWidth=stroke_w,
                    )
                    d.add(pl)
            elif shape_cfg.shape == "wedge":
                w = Wedge(
                    shape_cfg.x or 0, shape_cfg.y or 0,
                    shape_cfg.radius or 50,
                    shape_cfg.startAngle or shape_cfg.angle1 or 0,
                    shape_cfg.endAngle or shape_cfg.angle2 or 90,
                    fillColor=fill_c, strokeColor=stroke_c, strokeWidth=stroke_w,
                )
                d.add(w)
            elif shape_cfg.shape == "string" or shape_cfg.shape == "text":
                s = String(
                    shape_cfg.x or 0, shape_cfg.y or 0,
                    shape_cfg.text or "",
                    fontName=shape_cfg.fontName or "Helvetica",
                    fontSize=shape_cfg.fontSize or 12,
                    fillColor=fill_c or colors.black,
                )
                if shape_cfg.textAnchor:
                    s.textAnchor = shape_cfg.textAnchor
                d.add(s)
            elif shape_cfg.shape == "group":
                g = Group()
                d.add(g)

    return d


def build_flowable(item: FlowableItem, stylesheet) -> List[Flowable]:
    result = []

    if item.type == "paragraph":
        cfg = item.paragraph
        if not cfg:
            return result
        if cfg.customStyle:
            style = build_paragraph_style(cfg.styleName or "Custom", dict(cfg.customStyle), stylesheet)
        else:
            style_name = cfg.styleName or "Normal"
            style = stylesheet.get(style_name, stylesheet["Normal"])
        p = Paragraph(cfg.text, style, bulletText=cfg.bulletText)
        result.append(p)

    elif item.type == "spacer":
        cfg = item.spacer or SpacerConfig()
        result.append(Spacer(cfg.width, cfg.height))

    elif item.type == "table":
        cfg = item.table
        if not cfg:
            return result
        processed_data = []
        for row in cfg.data:
            processed_row = []
            for cell in row:
                if isinstance(cell, dict) and "type" in cell:
                    fi = FlowableItem(**cell)
                    sub_flowables = build_flowable(fi, stylesheet)
                    if len(sub_flowables) == 1:
                        processed_row.append(sub_flowables[0])
                    elif len(sub_flowables) > 1:
                        processed_row.append(sub_flowables)
                    else:
                        processed_row.append("")
                elif isinstance(cell, str) and ("<" in cell and ">" in cell):
                    processed_row.append(Paragraph(cell, stylesheet["Normal"]))
                else:
                    processed_row.append(cell)
            processed_data.append(processed_row)

        table_kwargs = {}
        if cfg.colWidths:
            table_kwargs["colWidths"] = cfg.colWidths
        if cfg.rowHeights:
            table_kwargs["rowHeights"] = cfg.rowHeights
        if cfg.repeatRows:
            table_kwargs["repeatRows"] = cfg.repeatRows
        if cfg.splitByRow is not None:
            table_kwargs["splitByRow"] = cfg.splitByRow
        if cfg.splitInRow is not None:
            table_kwargs["splitInRow"] = cfg.splitInRow
        if cfg.hAlign:
            table_kwargs["hAlign"] = cfg.hAlign

        t = Table(processed_data, **table_kwargs)

        if cfg.style:
            commands = build_table_style_commands(cfg.style)
            t.setStyle(TableStyle(commands))

        if cfg.spaceBefore is not None:
            t.spaceBefore = cfg.spaceBefore
        if cfg.spaceAfter is not None:
            t.spaceAfter = cfg.spaceAfter

        result.append(t)

    elif item.type == "image":
        cfg = item.image
        if not cfg:
            return result
        try:
            img_bytes = base64.b64decode(cfg.imageBase64, validate=True)
            img_stream = io.BytesIO(img_bytes)
            img_kwargs = {}
            if cfg.width:
                img_kwargs["width"] = cfg.width
            if cfg.height:
                img_kwargs["height"] = cfg.height
            img = Image(img_stream, **img_kwargs)
            result.append(img)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Image flowable error: {str(e)}")

    elif item.type == "pageBreak":
        result.append(PageBreak())

    elif item.type == "condPageBreak":
        cfg = item.condPageBreak or {"height": 72}
        result.append(CondPageBreak(cfg.get("height", 72)))

    elif item.type == "keepTogether":
        if item.keepTogether:
            sub_flowables = []
            for sub_item in item.keepTogether:
                sub_flowables.extend(build_flowable(sub_item, stylesheet))
            result.append(KeepTogether(sub_flowables))

    elif item.type == "hr":
        cfg = item.hr or HRFlowableConfig()
        hr_kwargs = {}
        if cfg.width:
            hr_kwargs["width"] = cfg.width
        if cfg.thickness:
            hr_kwargs["thickness"] = cfg.thickness
        if cfg.color:
            hr_kwargs["color"] = resolve_color(cfg.color)
        if cfg.spaceBefore is not None:
            hr_kwargs["spaceBefore"] = cfg.spaceBefore
        if cfg.spaceAfter is not None:
            hr_kwargs["spaceAfter"] = cfg.spaceAfter
        if cfg.hAlign:
            hr_kwargs["hAlign"] = cfg.hAlign
        if cfg.dashArray:
            hr_kwargs["dash"] = cfg.dashArray
        result.append(HRFlowable(**hr_kwargs))

    elif item.type == "listFlowable":
        cfg = item.listFlowable
        if not cfg:
            return result
        list_items = []
        for li in cfg.items:
            if isinstance(li, dict) and "type" in li:
                fi = FlowableItem(**li)
                sub = build_flowable(fi, stylesheet)
                for s in sub:
                    list_items.append(ListItem(s))
            elif isinstance(li, str):
                list_items.append(ListItem(Paragraph(li, stylesheet["Normal"])))
            else:
                list_items.append(ListItem(Paragraph(str(li), stylesheet["Normal"])))

        lf_kwargs = {}
        if cfg.bulletType:
            lf_kwargs["bulletType"] = cfg.bulletType
        if cfg.start is not None:
            lf_kwargs["start"] = cfg.start
        if cfg.bulletFontName:
            lf_kwargs["bulletFontName"] = cfg.bulletFontName
        if cfg.bulletFontSize:
            lf_kwargs["bulletFontSize"] = cfg.bulletFontSize
        if cfg.bulletOffsetY is not None:
            lf_kwargs["bulletOffsetY"] = cfg.bulletOffsetY
        if cfg.bulletDedent is not None:
            lf_kwargs["bulletDedent"] = cfg.bulletDedent
        if cfg.bulletDir:
            lf_kwargs["bulletDir"] = cfg.bulletDir
        if cfg.bulletFormat:
            lf_kwargs["bulletFormat"] = cfg.bulletFormat
        if cfg.leftIndent is not None:
            lf_kwargs["leftIndent"] = cfg.leftIndent
        if cfg.spaceBefore is not None:
            lf_kwargs["spaceBefore"] = cfg.spaceBefore
        if cfg.spaceAfter is not None:
            lf_kwargs["spaceAfter"] = cfg.spaceAfter

        result.append(ListFlowable(list_items, **lf_kwargs))

    elif item.type == "chart":
        cfg = item.chart
        if not cfg:
            return result
        drawing = build_chart_drawing(cfg)
        result.append(drawing)

    elif item.type == "drawing":
        cfg = item.drawing
        if not cfg:
            return result
        drawing = build_drawing(cfg)
        result.append(drawing)

    elif item.type == "barcode":
        cfg = item.barcode
        if not cfg:
            return result
        if cfg.barcodeType in ("QR", "QRCode"):
            qr_widget = qr.QrCodeWidget(cfg.value)
            bounds = qr_widget.getBounds()
            qr_width = bounds[2] - bounds[0]
            qr_height = bounds[3] - bounds[1]
            d = Drawing(cfg.width or qr_width, cfg.height or qr_height)
            d.add(qr_widget)
            result.append(d)
        elif cfg.barcodeType == "Code128":
            kwargs = {}
            if cfg.barWidth:
                kwargs["barWidth"] = cfg.barWidth
            if cfg.barHeight:
                kwargs["barHeight"] = cfg.barHeight
            kwargs["humanReadable"] = cfg.humanReadable if cfg.humanReadable is not None else True
            barcode_obj = code128.Code128(cfg.value, **kwargs)
            d = Drawing(cfg.width or 200, cfg.height or 80)
            d.add(barcode_obj)
            result.append(d)
        elif cfg.barcodeType == "Code39":
            kwargs = {}
            if cfg.barWidth:
                kwargs["barWidth"] = cfg.barWidth
            if cfg.barHeight:
                kwargs["barHeight"] = cfg.barHeight
            kwargs["humanReadable"] = cfg.humanReadable if cfg.humanReadable is not None else True
            barcode_obj = code39.Standard39(cfg.value, **kwargs)
            d = Drawing(cfg.width or 200, cfg.height or 80)
            d.add(barcode_obj)
            result.append(d)
        elif cfg.barcodeType == "EAN13":
            barcode_obj = eanbc.Ean13BarcodeWidget(cfg.value)
            d = Drawing(cfg.width or 200, cfg.height or 80)
            d.add(barcode_obj)
            result.append(d)
        elif cfg.barcodeType == "EAN8":
            barcode_obj = eanbc.Ean8BarcodeWidget(cfg.value)
            d = Drawing(cfg.width or 200, cfg.height or 80)
            d.add(barcode_obj)
            result.append(d)

    elif item.type == "toc":
        toc = TableOfContents()
        toc_cfg = item.toc or {}
        if "levelStyles" in toc_cfg:
            level_styles = []
            for ls in toc_cfg["levelStyles"]:
                level_styles.append(build_paragraph_style(f"TOCLevel", dict(ls), stylesheet))
            toc.levelStyles = level_styles
        if "dotsMinLevel" in toc_cfg:
            toc.dotsMinLevel = toc_cfg["dotsMinLevel"]
        result.append(toc)

    elif item.type == "nextTemplate":
        if item.nextTemplate:
            result.append(NextPageTemplate(item.nextTemplate))

    elif item.type == "frameBreak":
        result.append(FrameBreak())

    return result


@app.get("/", response_model=RootResponse)
async def root():
    return RootResponse(
        success=True,
        message="PDF Generation API powered by ReportLab. Use the endpoints below to generate PDFs.",
        endpoints={
            "/v1/generate/canvas": "POST - Generate PDF using low-level canvas operations",
            "/v1/generate/platypus": "POST - Generate PDF using high-level Platypus flowables",
            "/v1/capabilities": "GET - List all supported features and options",
        },
    )


@app.get("/v1/capabilities", response_model=CapabilitiesResponse)
async def capabilities():
    return CapabilitiesResponse(
        success=True,
        pagesizes=list(PAGESIZE_MAP.keys()),
        units=list(UNIT_MAP.keys()),
        alignments=list(ALIGNMENT_MAP.keys()),
        standardFonts=[
            "Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique",
            "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique",
            "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic",
            "Symbol", "ZapfDingbats",
        ],
        colors=[
            "black", "white", "red", "green", "blue", "yellow", "cyan", "magenta",
            "orange", "pink", "purple", "brown", "grey", "gray", "darkblue", "darkgreen",
            "darkred", "lightblue", "lightgreen", "lightgrey", "navy", "olive", "teal",
            "maroon", "aqua", "fuchsia", "lime", "silver", "gold", "coral",
            "hex (#RRGGBB)", "rgb [r, g, b] (0-1)", "cmyk [c, m, y, k] (0-1)",
        ],
        chartTypes=[
            "verticalBar", "horizontalBar", "line", "pie",
        ],
        barcodeTypes=[
            "Code128", "Code39", "EAN13", "EAN8", "QR", "QRCode",
            "USPS_4State", "FIM", "POSTNET",
        ],
        formFieldTypes=[
            "textfield", "checkbox", "radio", "listbox", "dropdown", "button",
        ],
        annotationTypes=[
            "linkURL", "linkRect", "linkAbsolute", "bookmarkPage",
            "bookmarkHorizontalAbsolute", "addOutlineEntry",
            "textAnnotation", "highlightAnnotation",
        ],
        flowableTypes=[
            "paragraph", "spacer", "table", "image", "pageBreak", "condPageBreak",
            "keepTogether", "hr", "listFlowable", "chart", "drawing",
            "barcode", "toc", "nextTemplate", "frameBreak",
        ],
        shapeOperations=[
            "rect", "roundRect", "circle", "ellipse", "wedge", "line", "lines",
            "grid", "bezier", "arc", "polygon", "crossHatch",
        ],
        textOperations=[
            "drawString", "drawRightString", "drawCentredString", "drawCenteredString",
            "drawAlignedString", "drawText", "textObject", "rotatedString", "setFont",
        ],
        transformOperations=[
            "translate", "rotate", "scale", "skew", "transform",
            "saveState", "restoreState",
        ],
        pathOperations=[
            "moveTo", "lineTo", "curveTo", "arc", "arcTo",
            "rect", "ellipse", "circle", "close", "draw", "clip",
        ],
        gradientTypes=["linear", "radial"],
    )


@app.post("/v1/generate/canvas", response_model=GenerationResponse)
async def generate_canvas_pdf(request: CanvasGenerationRequest):
    try:
        register_fonts(request.fonts)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Font registration error: {str(e)}")

    try:
        buffer = io.BytesIO()

        default_pagesize = resolve_pagesize(
            request.pagesize or "A4",
            request.orientation or "portrait",
        )

        canvas_kwargs = {"pagesize": default_pagesize}
        if request.compressLevel is not None:
            canvas_kwargs["pageCompression"] = request.compressLevel
        if request.invariant is not None:
            canvas_kwargs["invariant"] = request.invariant
        if request.verbosity is not None:
            canvas_kwargs["verbosity"] = request.verbosity

        c = canvas.Canvas(buffer, **canvas_kwargs)

        if request.metadata:
            md = request.metadata
            if md.title:
                c.setTitle(md.title)
            if md.author:
                c.setAuthor(md.author)
            if md.subject:
                c.setSubject(md.subject)
            if md.creator:
                c.setCreator(md.creator)
            if md.keywords:
                c.setKeywords(md.keywords)

        if request.encrypt:
            enc = request.encrypt
            if enc.get("userPassword") or enc.get("ownerPassword"):
                c.setEncrypt(canvas.Canvas)

        total_pages = len(request.pages)

        for page_idx, page_config in enumerate(request.pages):
            page_num = page_idx + 1

            if page_config.customWidth and page_config.customHeight:
                unit = UNIT_MAP.get(page_config.unit or request.unit or "pt", 1)
                page_w = page_config.customWidth * unit
                page_h = page_config.customHeight * unit
                c.setPageSize((page_w, page_h))
            elif page_config.pagesize:
                ps = resolve_pagesize(page_config.pagesize, page_config.orientation or "portrait")
                c.setPageSize(ps)
                page_w, page_h = ps
            else:
                page_w, page_h = default_pagesize

            if page_config.background:
                c.saveState()
                bg_color = resolve_color(page_config.background)
                c.setFillColor(bg_color)
                c.rect(0, 0, page_w, page_h, stroke=0, fill=1)
                c.restoreState()

            if page_config.operations:
                apply_ordered_operations(c, page_config.operations)
            else:
                if page_config.stateOps:
                    for state in page_config.stateOps:
                        apply_state(c, state)

                if page_config.transformOps:
                    apply_transform_operations(c, page_config.transformOps)

                if page_config.clipOps:
                    apply_clip_operations(c, page_config.clipOps)

                if page_config.gradientOps:
                    apply_gradient_operations(c, page_config.gradientOps)

                if page_config.shapeOps:
                    apply_shape_operations(c, page_config.shapeOps)

                if page_config.pathOps:
                    apply_path_operations(c, page_config.pathOps)

                if page_config.imageOps:
                    apply_image_operations(c, page_config.imageOps)

                if page_config.textOps:
                    apply_text_operations(c, page_config.textOps)

                if page_config.barcodeOps:
                    apply_barcode_operations(c, page_config.barcodeOps)

                if page_config.annotationOps:
                    apply_annotation_operations(c, page_config.annotationOps)

                if page_config.bookmarkOps:
                    apply_bookmark_operations(c, page_config.bookmarkOps)

                if page_config.formFieldOps:
                    apply_form_field_operations(c, page_config.formFieldOps)

            if page_config.watermark:
                apply_watermark(c, page_config.watermark, page_w, page_h)

            if page_config.header:
                apply_header_footer(c, page_config.header, page_w, page_h, True, page_num, total_pages)

            if page_config.footer:
                apply_header_footer(c, page_config.footer, page_w, page_h, False, page_num, total_pages)

            c.showPage()

        c.save()
        pdf_bytes = buffer.getvalue()
        encoded = base64.b64encode(pdf_bytes).decode("utf-8")

        return GenerationResponse(
            success=True,
            pageCount=total_pages,
            content=encoded,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)}")


@app.post("/v1/generate/platypus", response_model=GenerationResponse)
async def generate_platypus_pdf(request: PlatypusGenerationRequest):
    try:
        register_fonts(request.fonts)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Font registration error: {str(e)}")

    try:
        buffer = io.BytesIO()

        if request.customWidth and request.customHeight:
            unit = UNIT_MAP.get(request.unit or "pt", 1)
            page_size = (request.customWidth * unit, request.customHeight * unit)
        else:
            page_size = resolve_pagesize(
                request.pagesize or "A4",
                request.orientation or "portrait",
            )

        stylesheet = getSampleStyleSheet()

        if request.styles:
            for style_name, style_def in request.styles.items():
                try:
                    custom_style = build_paragraph_style(style_name, dict(style_def), stylesheet)
                    stylesheet.add(custom_style)
                except Exception:
                    pass

        page_count_holder = [0]
        total_pages_holder = [0]

        watermark_config = request.watermark
        header_config = request.header
        footer_config = request.footer

        def on_page(canvas_obj, doc):
            page_count_holder[0] += 1
            page_num = page_count_holder[0]
            page_w, page_h = doc.pagesize

            if watermark_config:
                apply_watermark(canvas_obj, watermark_config, page_w, page_h)

            if header_config:
                apply_header_footer(canvas_obj, header_config, page_w, page_h, True, page_num, total_pages_holder[0] or 99)

            if footer_config:
                apply_header_footer(canvas_obj, footer_config, page_w, page_h, False, page_num, total_pages_holder[0] or 99)

        def on_page_later(canvas_obj, doc):
            on_page(canvas_obj, doc)

        if request.pageTemplates:
            doc = BaseDocTemplate(
                buffer,
                pagesize=page_size,
                topMargin=request.topMargin or 72,
                bottomMargin=request.bottomMargin or 72,
                leftMargin=request.leftMargin or 72,
                rightMargin=request.rightMargin or 72,
            )

            templates = []
            for pt_config in request.pageTemplates:
                pt_pagesize = resolve_pagesize(
                    pt_config.pagesize or request.pagesize or "A4",
                    pt_config.orientation or request.orientation or "portrait",
                ) if pt_config.pagesize else page_size

                frames = []
                for fc in pt_config.frames:
                    frame = Frame(
                        fc.x, fc.y, fc.width, fc.height,
                        id=fc.id or f"frame_{len(frames)}",
                        leftPadding=fc.leftPadding or 6,
                        rightPadding=fc.rightPadding or 6,
                        topPadding=fc.topPadding or 6,
                        bottomPadding=fc.bottomPadding or 6,
                        showBoundary=fc.showBoundary or False,
                    )
                    frames.append(frame)

                wm = pt_config.watermark

                def make_on_page(watermark=wm):
                    def handler(canvas_obj, doc):
                        page_count_holder[0] += 1
                        page_num = page_count_holder[0]
                        page_w, page_h = doc.pagesize
                        if watermark:
                            apply_watermark(canvas_obj, watermark, page_w, page_h)
                        if watermark_config:
                            apply_watermark(canvas_obj, watermark_config, page_w, page_h)
                        if header_config:
                            apply_header_footer(canvas_obj, header_config, page_w, page_h, True, page_num, total_pages_holder[0] or 99)
                        if footer_config:
                            apply_header_footer(canvas_obj, footer_config, page_w, page_h, False, page_num, total_pages_holder[0] or 99)
                    return handler

                pt = PageTemplate(
                    id=pt_config.id,
                    frames=frames,
                    pagesize=pt_pagesize,
                    onPage=make_on_page(),
                )
                templates.append(pt)

            doc.addPageTemplates(templates)
        else:
            doc = SimpleDocTemplate(
                buffer,
                pagesize=page_size,
                topMargin=request.topMargin or 72,
                bottomMargin=request.bottomMargin or 72,
                leftMargin=request.leftMargin or 72,
                rightMargin=request.rightMargin or 72,
            )

        if request.metadata:
            md = request.metadata
            if md.title:
                doc.title = md.title
            if md.author:
                doc.author = md.author
            if md.subject:
                doc.subject = md.subject
            if md.creator:
                doc.creator = md.creator

        flowables = []
        for item in request.flowables:
            built = build_flowable(item, stylesheet)
            flowables.extend(built)

        if not flowables:
            flowables.append(Spacer(1, 1))

        if request.pageTemplates:
            doc.build(flowables)
        else:
            doc.build(flowables, onFirstPage=on_page, onLaterPages=on_page_later)

        total_pages_holder[0] = page_count_holder[0]

        if (header_config and header_config.includePageNumber) or (footer_config and footer_config.includePageNumber):
            buffer2 = io.BytesIO()
            page_count_holder[0] = 0

            if request.pageTemplates:
                doc2 = BaseDocTemplate(
                    buffer2,
                    pagesize=page_size,
                    topMargin=request.topMargin or 72,
                    bottomMargin=request.bottomMargin or 72,
                    leftMargin=request.leftMargin or 72,
                    rightMargin=request.rightMargin or 72,
                )
                templates2 = []
                for pt_config in request.pageTemplates:
                    pt_pagesize = resolve_pagesize(
                        pt_config.pagesize or request.pagesize or "A4",
                        pt_config.orientation or request.orientation or "portrait",
                    ) if pt_config.pagesize else page_size

                    frames2 = []
                    for fc in pt_config.frames:
                        frame = Frame(
                            fc.x, fc.y, fc.width, fc.height,
                            id=fc.id or f"frame_{len(frames2)}",
                            leftPadding=fc.leftPadding or 6,
                            rightPadding=fc.rightPadding or 6,
                            topPadding=fc.topPadding or 6,
                            bottomPadding=fc.bottomPadding or 6,
                            showBoundary=fc.showBoundary or False,
                        )
                        frames2.append(frame)

                    wm = pt_config.watermark

                    def make_on_page2(watermark=wm):
                        def handler(canvas_obj, doc):
                            page_count_holder[0] += 1
                            page_num = page_count_holder[0]
                            page_w, page_h = doc.pagesize
                            if watermark:
                                apply_watermark(canvas_obj, watermark, page_w, page_h)
                            if watermark_config:
                                apply_watermark(canvas_obj, watermark_config, page_w, page_h)
                            if header_config:
                                apply_header_footer(canvas_obj, header_config, page_w, page_h, True, page_num, total_pages_holder[0])
                            if footer_config:
                                apply_header_footer(canvas_obj, footer_config, page_w, page_h, False, page_num, total_pages_holder[0])
                        return handler

                    pt = PageTemplate(
                        id=pt_config.id,
                        frames=frames2,
                        pagesize=pt_pagesize,
                        onPage=make_on_page2(),
                    )
                    templates2.append(pt)
                doc2.addPageTemplates(templates2)
                doc2.build(flowables)
            else:
                doc2 = SimpleDocTemplate(
                    buffer2,
                    pagesize=page_size,
                    topMargin=request.topMargin or 72,
                    bottomMargin=request.bottomMargin or 72,
                    leftMargin=request.leftMargin or 72,
                    rightMargin=request.rightMargin or 72,
                )

                def on_page2(canvas_obj, doc):
                    page_count_holder[0] += 1
                    page_num = page_count_holder[0]
                    page_w, page_h = doc.pagesize
                    if watermark_config:
                        apply_watermark(canvas_obj, watermark_config, page_w, page_h)
                    if header_config:
                        apply_header_footer(canvas_obj, header_config, page_w, page_h, True, page_num, total_pages_holder[0])
                    if footer_config:
                        apply_header_footer(canvas_obj, footer_config, page_w, page_h, False, page_num, total_pages_holder[0])

                doc2.build(flowables, onFirstPage=on_page2, onLaterPages=on_page2)

            buffer = buffer2

        pdf_bytes = buffer.getvalue()
        encoded = base64.b64encode(pdf_bytes).decode("utf-8")

        return GenerationResponse(
            success=True,
            pageCount=page_count_holder[0] or total_pages_holder[0],
            content=encoded,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)}")