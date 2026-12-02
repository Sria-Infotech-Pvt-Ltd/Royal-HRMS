"""
User-facing messages of punch-time face verification (services_face_matching), kept apart so that module stays about
the matching rules. The reasoning behind each wording is kept next to it.
"""

_EMBEDDING_REQUIRED_MESSAGE = (
    'Face verification is required for clock-in. Please allow camera access and try again.'
)
# Deliberately not lighting-flavored (the pre-FR-2 text said "try again in
# good lighting" for a genuine embedding mismatch — misleading, per the FR-1
# audit). Still allows a retry, unlike _LOW_CONFIDENCE_MESSAGE's hard
# reject below — an outright mismatch can be a real different-person
# attempt a registered employee's own next capture would simply pass.
# Framed as "we couldn't match", not "your face didn't match", since the
# cause could equally be a marginal registration reference, not the
# employee's fault.
_EMBEDDING_MISMATCH_MESSAGE = (
    "We couldn't match your face to your registered Face ID. You can try again, or contact "
    "your HR representative if this keeps happening."
)
# Distinct from _EMBEDDING_MISMATCH_MESSAGE on purpose — the low-confidence
# band (see FACE_MATCH_LOW_CONFIDENCE_MARGIN above) is a hard reject with no
# escalation path for this specific employee/reference pair, so telling them
# to retry in better lighting is actively false: the frontend's own capture
# flow already enforces lighting/quality before an embedding is ever
# submitted, and a fresh capture right now cannot change the outcome.
_LOW_CONFIDENCE_MESSAGE = (
    'Face verification failed and trying again right now won’t change the result. '
    'Please contact your HR representative to review or refresh your Face ID registration.'
)
_ATTEMPT_CAP_MESSAGE = (
    'Too many failed face verification attempts. Please wait a few minutes before trying '
    'again, or contact HR if this keeps happening.'
)
_REPLAY_MESSAGE = (
    'That face capture looks like it was already used. Please capture a fresh photo and try again.'
)
_INSECURE_TRANSPORT_MESSAGE = (
    'Face verification requires a secure connection. Please reload the page and try again.'
)
_LIVENESS_FAILED_MESSAGE = (
    'Liveness check did not pass. Please try again in good lighting, facing the camera directly.'
)
