"""Custom DesiRedact recognizers (one module per entity type)."""

from .bank_account import BankAccountRecognizer
from .driving_licence import InDrivingLicenceRecognizer
from .ifsc import IfscRecognizer
from .person import IndianAwareSpacyRecognizer, IndianNameRecognizer
from .phone import InPhoneRecognizer
from .pin_code import PinCodeRecognizer
from .upi import UpiIdRecognizer
from .vehicle import InVehicleRegistrationRecognizer

__all__ = [
    "BankAccountRecognizer",
    "IfscRecognizer",
    "InDrivingLicenceRecognizer",
    "InPhoneRecognizer",
    "InVehicleRegistrationRecognizer",
    "IndianAwareSpacyRecognizer",
    "IndianNameRecognizer",
    "PinCodeRecognizer",
    "UpiIdRecognizer",
]
