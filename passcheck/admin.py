from django.contrib import admin

from passcheck.models import (
    EligibilityRule,
    TeamRelationship,
    PasscheckVerification,
)

admin.site.register(TeamRelationship)
admin.site.register(EligibilityRule)
admin.site.register(PasscheckVerification)
