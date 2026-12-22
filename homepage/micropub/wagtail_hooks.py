from wagtail import hooks
from wagtail.admin.rich_text.editors.draftail.features import EntityFeature

from .rich_text import PHOTO_ENTITY, PHOTO_FEATURE, PhotoElementHandler, photo_html


@hooks.register("register_rich_text_features")
def register_photo_feature(features):
    """Let the editor keep the photos in a text. It has no label or icon, so there is no button."""
    features.register_editor_plugin("draftail", PHOTO_FEATURE, EntityFeature({"type": PHOTO_ENTITY}))
    features.register_converter_rule(
        "contentstate",
        PHOTO_FEATURE,
        {
            "from_database_format": {"photo[html]": PhotoElementHandler(PHOTO_ENTITY)},
            "to_database_format": {"entity_decorators": {PHOTO_ENTITY: photo_html}},
        },
    )
