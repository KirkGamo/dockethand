"""The users the site checks act as.

On the demo site they are the demo's own people. Anywhere else each is a stand-in created inside the
checks' transaction with the same roles as the demo user it stands for (those the site has), so the
checks that need only "a Dockethand User", "a System Manager" or "a user with shop floor roles" run
on any site and are rolled back with everything else.
"""

from dataclasses import dataclass

import frappe

from dockethand.demo.data.users import USERS

# Demo users by job title, as the checks refer to them.
DIRECTOR = "Managing Director"
PROJECT_MANAGER = "Project Manager"
PURCHASING = "Purchasing Officer"
SUPERVISOR = "Shop Floor Supervisor"
# Stand-ins are named for the check, with a random part so a name never meets a real user.
STAND_IN_DOMAIN = "example.com"
# Frappe's caches that list users. Inserting a user clears them; something may fill them again before
# the rollback, so they are cleared once more afterwards.
USER_LIST_KEYS = ("users_for_mentions", "enabled_users")


@dataclass(frozen=True)
class People:
	# Kiri Hemara on the demo site: a Dockethand User who owns the conversation the isolation checks
	# try to reach.
	owner: str
	# Sione Tupou: shop floor roles only, the most restricted Dockethand User.
	supervisor: str
	# Priya Sharma: purchasing roles.
	purchasing: str
	# Andrew Mackay: a System Manager with every business role.
	director: str
	# The users this run created, removed again by the rollback; empty on the demo site.
	stand_ins: tuple[str, ...] = ()
	# Whether these are the demo's own users, on the demo site.
	demo: bool = False

	def describe(self) -> str:
		return (
			f"owner and project manager {self.owner}, supervisor {self.supervisor}, "
			f"purchasing officer {self.purchasing}, managing director {self.director}"
		)


def _demo_email(title: str) -> str:
	return next(user.email for user in USERS if user.job_title == title)


def demo_people() -> People:
	return People(
		owner=_demo_email(PROJECT_MANAGER),
		supervisor=_demo_email(SUPERVISOR),
		purchasing=_demo_email(PURCHASING),
		director=_demo_email(DIRECTOR),
		demo=True,
	)


class StandInRefused(Exception):
	"""The site would not let the check create a stand-in user. That is the site's own rules for new
	users speaking (a creation limit, a mandatory custom field, a validation hook, a password policy),
	not a security failure."""


def _stand_in(title: str, tag: str, missing: dict[str, list[str]]) -> str:
	"""A user with the roles the demo user of this job title holds, those that exist on the site. The
	roles left out are recorded in `missing`."""
	demo = next(user for user in USERS if user.job_title == title)
	email = f"dockethand-check-{title.lower().replace(' ', '-')}-{tag}@{STAND_IN_DOMAIN}"
	roles = [role for role in demo.roles if frappe.db.exists("Role", role)]
	missing[title] = [role for role in demo.roles if role not in roles]
	try:
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Check",
				"last_name": title,
				"send_welcome_email": 0,
				"roles": [{"role": role} for role in roles],
			}
		).insert(ignore_permissions=True)
	except Exception as error:
		frappe.clear_messages()
		raise StandInRefused(
			f"this site would not let the check create its stand-in {title.lower()} ({email}): "
			f"{type(error).__name__}: {error}. That comes from the site's own rules for new users (a "
			"limit on creating users, a mandatory custom field on User, a validation hook or a password "
			"policy), not from a security failure; nothing was checked"
		) from error
	return email


def stand_in_people(made: list[str], missing: dict[str, list[str]]) -> People:
	"""Stand-ins for the four demo users. Call inside the checks' transaction, as Administrator. Each
	user is added to `made` as soon as it exists, so a run that fails part way can still forget it."""
	tag = frappe.generate_hash(length=6)
	emails = {}
	for title in (PROJECT_MANAGER, SUPERVISOR, PURCHASING, DIRECTOR):
		emails[title] = _stand_in(title, tag, missing)
		made.append(emails[title])
	return People(
		owner=emails[PROJECT_MANAGER],
		supervisor=emails[SUPERVISOR],
		purchasing=emails[PURCHASING],
		director=emails[DIRECTOR],
		stand_ins=tuple(made),
	)


def forget(users: tuple[str, ...]) -> None:
	"""After the rollback, drop what Frappe cached about users that no longer exist.

	`frappe.clear_cache(user=…)` covers the per-user hashes Frappe knows about. It leaves the
	notification config hash and keys that merely end in the user's name, such as each doctype's
	masked fields (`masked_fields::<doctype>::<parent>::<user>`), so those go by name.
	"""
	for user in users:
		frappe.clear_cache(user=user)
		frappe.cache.hdel("notification_config", user)
		frappe.cache.delete_value(frappe.cache.keys(frappe.cache.make_key(f"*{user}*")), make_keys=False)
	if users:
		for key in USER_LIST_KEYS:
			frappe.cache.delete_key(key)
