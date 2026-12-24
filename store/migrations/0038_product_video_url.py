from django.db import migrations, models

class Migration(migrations.Migration):

    dependencies = [
            ('store', '0037_alter_flashsaleitem_unique_together'),
                ]

    operations = [
                            migrations.AddField(
                                        model_name='product',
                                                    name='video_url',
                                                                field=models.URLField(blank=True, help_text='Paste Cloudinary video link here. No upload needed.', null=True),
                                                                        ),
                                                                            ]