from design.drafts import COLORS
from web_support import COLOR_LABELS, MODE_LABELS, esc, millimetres, page


def build_proof_layout(assessment):
    if assessment.missing:
        raise ValueError('签样落点未齐')
    result = assessment.formal
    return {
        'class_id': result['class_id'], 'sheet_id': result['sheet_id'], 'width': result['width'],
        'sealed_revision': result['revision']['revision_id'],
        'lines': [{'color': color, **result['colors'][color]} for color in COLORS],
    }


def render_proof(proof):
    rows = []
    for line in proof['lines']:
        color = line['color']
        rows.append(f'<tr id="proof-{color}"><th>{COLOR_LABELS[color]}</th>'
                    f'<td>{millimetres(line["paper_mm"])}</td><td>{MODE_LABELS[line["mode"]]}</td>'
                    f'<td>{esc(line["source_revision"])}</td><td>{esc(line["batch_id"])}</td></tr>')
    return page('套印签样', f'<p>签样号 {esc(proof["proof_id"])}　班次 {esc(proof["class_id"])}</p>'
                f'<p>原纸 {esc(proof["sheet_id"])}　纸宽 {proof["width"]} mm　'
                f'签样时现行稿 {esc(proof["sealed_revision"])}</p>'
                '<table><thead><tr><th>色版</th><th>纸坐标</th><th>依据</th><th>来源稿</th>'
                '<th>办理批次</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>')
