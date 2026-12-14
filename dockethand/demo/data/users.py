"""Demo users. Their password comes from the DEMO_USER_PASSWORD environment variable."""

from dataclasses import dataclass

from dockethand.demo.data.company import DOMAIN
from dockethand.demo.helpers import email_for

PASSWORD_ENV = "DEMO_USER_PASSWORD"
DOCKETHAND_ROLE = "Dockethand User"


@dataclass(frozen=True)
class DemoUser:
	first_name: str
	last_name: str
	job_title: str
	roles: tuple[str, ...]
	# Desk modules hidden from the user; their roles already deny the documents.
	blocked_modules: tuple[str, ...] = ()

	@property
	def email(self) -> str:
		return email_for(self.first_name, self.last_name, DOMAIN)


USERS = (
	DemoUser(
		"Andrew",
		"Mackay",
		"Managing Director",
		(
			"System Manager",
			"Accounts Manager",
			"Accounts User",
			"Sales Manager",
			"Sales User",
			"Purchase Manager",
			"Purchase User",
			"Purchase Master Manager",
			"Stock Manager",
			"Stock User",
			"Item Manager",
			"Manufacturing Manager",
			"Manufacturing User",
			"Projects Manager",
			"Projects User",
			"Quality Manager",
			"Report Manager",
			DOCKETHAND_ROLE,
		),
	),
	DemoUser(
		"Kiri",
		"Hemara",
		"Project Manager",
		(
			"Projects Manager",
			"Projects User",
			"Sales User",
			"Purchase User",
			"Stock User",
			"Manufacturing User",
			DOCKETHAND_ROLE,
		),
	),
	DemoUser(
		"Priya",
		"Sharma",
		"Purchasing Officer",
		(
			"Purchase Manager",
			"Purchase User",
			"Purchase Master Manager",
			"Stock User",
			"Item Manager",
			DOCKETHAND_ROLE,
		),
	),
	DemoUser(
		"Sione",
		"Tupou",
		"Shop Floor Supervisor",
		("Manufacturing User", "Stock User", DOCKETHAND_ROLE),
		blocked_modules=("Accounts", "Selling", "Buying", "CRM"),
	),
)
