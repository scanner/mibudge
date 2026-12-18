# Make Transaction.bank_transaction_id unique within a bank account.
#
# sync-scrape now matches on the importer's transaction id, so two rows
# in one account must never share one.  NULLs are distinct under the
# constraint; a blank id is not, so blanks become NULL first (the
# transactions API accepted blank ids before this change).
#
# Reverses: the constraint is dropped and the NULLs stay NULL.

from django.db import migrations, models


def blank_ids_to_null(apps, schema_editor):
    """Turn every blank bank_transaction_id into NULL."""
    Transaction = apps.get_model("moneypools", "Transaction")
    Transaction.objects.filter(bank_transaction_id="").update(
        bank_transaction_id=None
    )


class Migration(migrations.Migration):

    dependencies = [
        ("moneypools", "0044_last_posted_through_help_text"),
    ]

    operations = [
        migrations.RunPython(blank_ids_to_null, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="transaction",
            constraint=models.UniqueConstraint(
                fields=("bank_account", "bank_transaction_id"),
                name="transaction_bank_transaction_id_unique_per_account",
            ),
        ),
    ]
