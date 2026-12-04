"""Row lookup shared by the write views.

The conditional-update tests (``test_claim_conditional_update_has_single_winner``
and ``test_concurrent_reassignment_loses_the_clear``) patch
``officials.selfservice.get_object_or_404`` to interleave a competing write
between the read and the conditional UPDATE. Resolving the lookup through the
package namespace at call time keeps that seam working after the module became
a package, so those tests stay unchanged.
"""


def get_object_or_404(model, **kwargs):
    # Imported lazily: ``officials.selfservice`` imports the views, which in
    # turn import this module, so a module-level import would be circular.
    from officials import selfservice

    return selfservice.get_object_or_404(model, **kwargs)
