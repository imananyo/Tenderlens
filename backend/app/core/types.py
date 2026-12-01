from typing import Annotated

from pydantic import StringConstraints

# Lenient e-mail check (accepts internal domains such as .local that strict validators reject).
EmailStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[^@\s]+@[^@\s]+\.[A-Za-z0-9-]{2,}$", max_length=255),
]
