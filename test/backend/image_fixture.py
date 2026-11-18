"""A decoded image rather than arbitrary bytes labelled as a JPEG."""
import io

def jpeg_bytes():
    from PIL import Image
    output = io.BytesIO()
    Image.new('RGB', (2, 2), 'white').save(output, 'JPEG')
    return output.getvalue()
