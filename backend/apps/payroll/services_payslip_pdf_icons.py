"""Outline icons for the payslip, drawn as vector paths (crisp at any zoom, no icon font or image file, nothing added to the text layer).

Each icon is drawn in a 1 x 1 box (y upwards) that draw_icon() scales to the size asked for, with round line caps and joins.
"""


def _location(c):
    path = c.beginPath()
    path.moveTo(0.5, 0.04)
    # From the tip to the circle's left tangent, over the top, back down to the tip.
    path.arcTo(0.2, 0.32, 0.8, 0.92, startAng=211, extent=-242)
    path.close()
    c.drawPath(path, stroke=1, fill=0)
    c.circle(0.5, 0.62, 0.1, stroke=1, fill=0)


def _email(c):
    c.roundRect(0.06, 0.18, 0.88, 0.64, 0.08, stroke=1, fill=0)
    path = c.beginPath()
    path.moveTo(0.1, 0.76)
    path.lineTo(0.5, 0.46)
    path.lineTo(0.9, 0.76)
    c.drawPath(path, stroke=1, fill=0)


def _website(c):
    c.circle(0.5, 0.5, 0.42, stroke=1, fill=0)
    c.ellipse(0.32, 0.08, 0.68, 0.92, stroke=1, fill=0)
    c.line(0.08, 0.5, 0.92, 0.5)
    c.line(0.16, 0.73, 0.84, 0.73)
    c.line(0.16, 0.27, 0.84, 0.27)


def _employee(c):
    c.circle(0.5, 0.7, 0.18, stroke=1, fill=0)
    path = c.beginPath()
    path.moveTo(0.14, 0.08)
    path.curveTo(0.14, 0.34, 0.3, 0.46, 0.5, 0.46)
    path.curveTo(0.7, 0.46, 0.86, 0.34, 0.86, 0.08)
    path.close()
    c.drawPath(path, stroke=1, fill=0)


def _calendar(c):
    c.roundRect(0.08, 0.08, 0.84, 0.74, 0.08, stroke=1, fill=0)
    c.line(0.08, 0.6, 0.92, 0.6)
    c.line(0.32, 0.72, 0.32, 0.94)
    c.line(0.68, 0.72, 0.68, 0.94)
    for x in (0.3, 0.5, 0.7):
        c.circle(x, 0.38, 0.035, stroke=0, fill=1)
    c.circle(0.3, 0.22, 0.035, stroke=0, fill=1)


def _banknote(c):
    c.roundRect(0.04, 0.22, 0.92, 0.56, 0.06, stroke=1, fill=0)
    c.circle(0.5, 0.5, 0.13, stroke=1, fill=0)
    c.line(0.18, 0.4, 0.18, 0.6)
    c.line(0.82, 0.4, 0.82, 0.6)


def _wallet(c):
    c.roundRect(0.06, 0.12, 0.88, 0.62, 0.08, stroke=1, fill=0)
    path = c.beginPath()
    path.moveTo(0.14, 0.74)
    path.lineTo(0.66, 0.9)
    path.lineTo(0.72, 0.74)
    c.drawPath(path, stroke=1, fill=0)
    c.roundRect(0.6, 0.33, 0.34, 0.2, 0.05, stroke=1, fill=0)
    c.circle(0.71, 0.43, 0.035, stroke=0, fill=1)


def _chart(c):
    path = c.beginPath()
    path.moveTo(0.08, 0.92)
    path.lineTo(0.08, 0.08)
    path.lineTo(0.92, 0.08)
    c.drawPath(path, stroke=1, fill=0)
    for x, height in ((0.22, 0.34), (0.44, 0.62), (0.66, 0.46)):
        c.rect(x, 0.08, 0.14, height, stroke=1, fill=0)


def _layers(c):
    top = c.beginPath()
    top.moveTo(0.5, 0.92)
    top.lineTo(0.94, 0.7)
    top.lineTo(0.5, 0.48)
    top.lineTo(0.06, 0.7)
    top.close()
    c.drawPath(top, stroke=1, fill=0)
    for y in (0.5, 0.3):
        chevron = c.beginPath()
        chevron.moveTo(0.06, y)
        chevron.lineTo(0.5, y - 0.22)
        chevron.lineTo(0.94, y)
        c.drawPath(chevron, stroke=1, fill=0)


def _lock(c):
    c.roundRect(0.14, 0.06, 0.72, 0.52, 0.08, stroke=1, fill=0)
    path = c.beginPath()
    path.moveTo(0.3, 0.58)
    path.arcTo(0.3, 0.5, 0.7, 0.94, startAng=180, extent=-180)
    path.lineTo(0.7, 0.58)
    c.drawPath(path, stroke=1, fill=0)
    c.circle(0.5, 0.34, 0.06, stroke=0, fill=1)


ICONS = {
    'location': _location, 'email': _email, 'website': _website, 'employee': _employee, 'calendar': _calendar,
    'banknote': _banknote, 'wallet': _wallet, 'chart': _chart, 'layers': _layers, 'lock': _lock,
}


def draw_icon(c, name: str, x: float, y: float, size: float, colour, stroke: float = 0.75) -> None:
    """Draws icon `name` in the size x size box whose bottom-left corner is (x, y), lines `stroke` points wide."""
    c.saveState()
    c.translate(x, y)
    c.scale(size, size)
    c.setLineWidth(stroke / size)
    c.setLineCap(1)
    c.setLineJoin(1)
    c.setStrokeColor(colour)
    c.setFillColor(colour)
    ICONS[name](c)
    c.restoreState()
