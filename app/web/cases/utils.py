import logging

import requests

from web.forms.statics import FORMS_SLUG_BY_FEDERATION_TYPE
from web.users.statics import WONEN, WONINGCORPORATIE_MEDEWERKER

logger = logging.getLogger(__name__)

STADSDEEL_API_URL = "https://api.data.amsterdam.nl/v1/benkagg/adresseerbareobjecten/%s"


def get_form_slugs_for_user(user):
    """
    Forms the user can see the submitted data of, None means no restriction.
    Wonen and corporations can only see the forms meant for their type of organization.
    """
    if not any(
        user_type in [WONEN, WONINGCORPORATIE_MEDEWERKER]
        for user_type in user.user_type_values
    ):
        return None
    organization = user.federation.organization if user.federation else None
    if not organization:
        return []
    return FORMS_SLUG_BY_FEDERATION_TYPE.get(organization.federation_type, [])


def get_stadsdeel(nummeraanduiding_id):
    try:
        response = requests.get(STADSDEEL_API_URL % nummeraanduiding_id, timeout=10)
        response.raise_for_status()
        return response.json().get("gebiedenStadsdeelNaam")
    except (requests.exceptions.RequestException, ValueError) as e:
        logger.error(f"Request error stadsdeel: {e}")
        return None
