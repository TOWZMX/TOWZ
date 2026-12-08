from django.core.validators import RegexValidator

clabe_validator = RegexValidator(r"^\d{18}$", "La CLABE debe tener 18 dígitos.")
rfc_validator = RegexValidator(r"^[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}$", "RFC inválido (12 o 13 caracteres).")
