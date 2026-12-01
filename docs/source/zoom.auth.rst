zoom.auth package
=================

Password hashing policy
-----------------------

Set the bcrypt-SHA256 cost for a site in its ``site.ini``::

    [auth]
    password_hash_cost = 12

The default target cost is 12. The supported range is 10–31; each increase
of one roughly doubles the work. New passwords use the target cost.
Existing hashes migrate to the target on successful password verification,
whether that raises or lowers their cost. To retain cost 14 on an existing
site, set ``password_hash_cost = 14`` before upgrading Zoom.

The first password login that migrates a hash does both the old verification
and the new hash; subsequent logins use the new cost. Existing sessions do
not migrate hashes.

Module contents
---------------

.. automodule:: zoom.auth
    :members:
    :undoc-members:
    :show-inheritance:
