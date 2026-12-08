"""Custom DesiRedact recognizers (one module per entity type)."""

from .aadhaar import InAadhaarCueGuardRecognizer
from .bank_account import BankAccountRecognizer
from .card import GuardedCreditCardRecognizer
from .driving_licence import InDrivingLicenceRecognizer
from .gstin import InGstinChecksumRecognizer
from .ifsc import IfscRecognizer
from .passport import InPassportCueRecognizer
from .person import IndianAwareSpacyRecognizer, IndianNameRecognizer
from .phone import InPhoneRecognizer
from .pin_code import PinCodeRecognizer
from .upi import UpiIdRecognizer
from .vehicle import InVehicleRegistrationRecognizer
from .voter import InVoterOldFormatRecognizer

__all__ = [
    "BankAccountRecognizer",
    "InAadhaarCueGuardRecognizer",
    "GuardedCreditCardRecognizer",
    "IfscRecognizer",
    "InGstinChecksumRecognizer",
    "InDrivingLicenceRecognizer",
    "InPassportCueRecognizer",
    "InPhoneRecognizer",
    "InVehicleRegistrationRecognizer",
    "InVoterOldFormatRecognizer",
    "IndianAwareSpacyRecognizer",
    "IndianNameRecognizer",
    "PinCodeRecognizer",
    "UpiIdRecognizer",
]
