from aiogram.fsm.state import State, StatesGroup


class Auth(StatesGroup):
    waiting_phone  = State()   # waiting for phone number in international format
    waiting_code   = State()   # waiting for the OTP
    waiting_2fa    = State()   # waiting for 2FA cloud password


class AddAdmin(StatesGroup):
    waiting_for_target  = State()   # user sent /addadmin, waiting for @username/id
    choosing_channels   = State()   # showing the inline channel-picker
    processing          = State()   # promoting in progress
    waiting_for_retry   = State()   # summary shown, retry button available
