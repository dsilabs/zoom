zoom.auth package
=================

Password hashing policy
-----------------------

Set the bcrypt-SHA256 cost for a site in its ``site.ini``::

    [auth]
    password_hash_cost = 12

The default cost is 12. The supported range is 10–31; each increase of one
roughly doubles the work. An explicit setting is the target for new
passwords and for existing passwords after successful verification, even
when it lowers the cost. If the setting is omitted, Zoom uses cost 12 for
new passwords and upgrades but preserves existing higher-cost hashes.

The first password login that migrates a hash does both the old verification
and the new hash; subsequent logins use the new cost. Existing sessions do
not migrate hashes. Removing the setting prevents further downgrades but
does not restore hashes already migrated.

Module contents
---------------

.. automodule:: zoom.auth
    :members:
    :undoc-members:
    :show-inheritance:
