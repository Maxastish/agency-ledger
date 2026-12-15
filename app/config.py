from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    jwt_secret_key: str
    company_name: str = "AgencyLedger"
    jira_base_url: str = ""
    jira_email: str = ""
    jira_api_token: str = ""
    google_sheets_service_account_json_b64: str = ""
    google_outstaff_spreadsheet_id: str = ""
    google_outstaff_pnl_tab: str = "PnL_2026"
    google_outsource_budget_spreadsheet_id: str = ""
    google_outsource_budget_tab: str = "PnL"
    google_services_budget_spreadsheet_id: str = ""
    google_company_pnl_spreadsheet_id: str = ""
    admin_email: str = ""
    admin_password: str = ""
    admin_name: str = "Admin"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    alert_email_to: str = ""

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache
def get_settings() -> Settings:
    return Settings()
