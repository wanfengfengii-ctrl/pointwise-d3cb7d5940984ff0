from proof.archive import save_sealed_proof
from proof.eligibility import assess_seal
from proof.layout import build_proof_layout


def seal_proof(db, class_id, sheet_id):
    with db:
        db.execute('BEGIN IMMEDIATE')
        assessment = assess_seal(db, class_id, sheet_id)
        if assessment.missing:
            return {'status': 'pending', 'class_id': class_id, 'sheet_id': sheet_id,
                    'missing': list(assessment.missing)}
        return save_sealed_proof(db, build_proof_layout(assessment))
