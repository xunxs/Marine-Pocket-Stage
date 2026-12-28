"""Optional low-decoration TCP and mixer layout. Inherit all native controls."""
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipInfo

from PIL import Image, ImageDraw


def layout(night):
    # The flat translucent header already protects the label on both black
    # and white tracks. Retain the host tint but omit the default colour ramps.
    # REAPER enumerates a section only when a native element is named.
    lines = ['Layout "Quiet - 静海" "Quiet"',
             '  set tcp.pan .',
             '  set tcp.custom.marineWings [0]',
             '  set tcp.custom.marineFocus [0]',
             '  set tcp.custom.nameMist [0]',
             '  set mcp.pan .']
    if night:
        for area in ('tcp', 'mcp'):
            for layer in ('marineField', 'marineFade', 'marineDusk'):
                lines.append(f'  set {area}.custom.{layer} [0]')
    lines += ['EndLayout', 'GlobalLayout "Quiet - 静海"']
    return ('\n' + '\n'.join(lines) + '\n').encode('utf8')


def card(tcp, selected, night):
    from build_theme import guides
    w, h = (300, 94) if tcp else (84, 320)
    bed = ('#2b324b' if selected else '#20263b') if night else ('#e9f2ff' if selected else '#f2f7ff')
    rim = ('#f3a0be' if night else '#ba5485') if selected else ('#39445e' if night else '#c8d5ec')
    well = '#151d32' if night else '#e6effc'
    line = '#414e6e' if night else '#c4d3ee'
    image = Image.new('RGBA', (w, h))
    d = ImageDraw.Draw(image)
    d.rectangle((1, 1, w-2, h-2), bed, outline=rim, width=2 if selected else 1)
    if tcp:
        # Collapsed tracks shrink the background behind a full-size name.
        # Keep its tint continuous; no horizontal line may cross a glyph.
        fill = (41, 50, 77, 216) if night else (233, 244, 255, 215)
        if not selected:
            fill = (30, 37, 58, 212) if night else (244, 249, 255, 212)
        d.rectangle((3, 3, w-26, h-4), fill)
        d.rectangle((3, 3, 5, h-4), (0, 0, 0, 0))
        d.rounded_rectangle((w-25, 5, w-8, h-9), 4, well, line)
        return guides(image, 14, 31, 29, 11)
    header = (34, 42, 67, 190) if night else (239, 247, 255, 193)
    d.rectangle((3, 3, w-4, 25), header)
    if selected:
        d.line((4, 4, 4, 24), '#ffce6a' if night else '#a1456d', width=2)
    for x, width in ((14, 30), (47, 20)):
        d.rounded_rectangle((x, 112, x+width-1, h-29), 4, well, line)
    d.rectangle((6, h-9, w-7, h-7), (0, 0, 0, 0))
    return guides(image, 10, w-13, 121, 36)


def grip(tcp, night):
    # Keep the original hit area and centre. Turn the grip perpendicular
    # to travel so neighbouring faders can be compared at a glance.
    w, h = (16, 18) if tcp else (22, 24)
    image = Image.new('RGBA', (w, h))
    d = ImageDraw.Draw(image)
    rim, face, light, ink = (('#647da7', '#91acd2', '#b7d6ed', '#192a4a') if night else
                             ('#486996', '#6384b6', '#91b5db', '#ffffff'))
    d.rounded_rectangle((0, 0, w-1, h-2), 3, face, rim)
    d.line((3, 1, w-4, 1), light)
    if tcp:
        d.rectangle((w//2-1, 4, w//2, h-6), ink)
    else:
        d.rectangle((3, h//2-1, w-4, h//2), ink)
    return image


def write(out, root, night):
    def emit(path, image):
        buf = BytesIO()
        image.save(buf, format='PNG')
        out.writestr(ZipInfo(f'{root}/{path}', (2026, 12, 28, 0, 0, 0)), buf.getvalue(), ZIP_DEFLATED)

    for area in ('tcp', 'mcp'):
        tcp = area == 'tcp'
        for selected in (False, True):
            suffix = 'sel' if selected else ''
            emit(f'Quiet/{area}_bg{suffix}.png', card(tcp, selected, night))
        thumb = grip(tcp, night)
        for dpi in (100, 150, 200):
            folder = '' if dpi == 100 else f'{dpi}/'
            size = tuple(n*dpi//100 for n in thumb.size)
            emit(f'{folder}Quiet/{area}_volthumb.png', thumb.resize(size, Image.Resampling.NEAREST))
