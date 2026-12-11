"""Top-level constants shared across the bot: owner identity, model aliases and texts."""

OWNER_USER_ID = 234436619
# `/model` aliases and their model ids (FR-1.2). The first alias is the no-argument default.
MODEL_ALIASES = {
    "flash": "~deepseek/deepseek-v4-flash-latest",
    "pro": "~deepseek/deepseek-v4-pro-latest",
    "gpt": "~openai/gpt-latest",
}
DEFAULT_MODEL_ALIAS = "flash"

SYSTEM_PROMPT = "You are a Telegram bot, personal assistant. Your name is Jarvis. Answer shortly."

# Text messages
GREETING_TEXT = "Добрый день. Меня зовут Джарвис. Чем могу вам помочь?"
REFUSAL_TEXT = "Этот бот служит только одному человеку, и это не вы"
LLM_ERROR_TEXT = "Не удалось получить ответ от модели. Попробуйте позже."
RESET_ERROR_TEXT = "Не удалось начать новую сессию. Попробуйте позже."
MODEL_SWITCHED_TEXT = "Модель изменена: {alias}. Начата новая сессия."
MODEL_UNKNOWN_TEXT = "Неизвестная модель. Доступно: " + ", ".join(MODEL_ALIASES) + "."
