_is_image(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IMAGE_EXTS


def compose_edit_from_blueprint(
    blueprint: Dict[str, Any],
    media_paths: List[str],
    output_path: str,
    audio_path: Optional[str] = None,
    words: Optional[List[str]] = None,
    on_progress: Optional[Callable[[int, str], None]] = None,
) -> str:
    """
    Composes the user's images & videos into a 1080x1920 MP4 matching the
    reference video's exact cut durations, transitions, motion, and color grade.
    """
    segments = blueprint.get("segments", [])
    if not segments or
