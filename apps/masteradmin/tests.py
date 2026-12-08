from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class SystemMonitorTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.master = user_model.objects.create_superuser(
            username='system-master',
            email='system-master@example.com',
            password='test-password',
        )
        self.admin = user_model.objects.create_user(
            username='system-admin',
            password='test-password',
        )

    def test_monitor_page_is_master_only(self):
        login_response = self.client.get(reverse('login'))
        self.assertContains(login_response, 'app-icon-192.png')
        self.assertContains(login_response, 'tatkal-pick-icon.svg')

        self.client.force_login(self.master)
        response = self.client.get(reverse('master_system'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'System monitor')
        self.assertContains(response, 'app-icon-192.png')
        self.assertContains(response, 'tatkal-pick-icon.svg')
        self.assertContains(response, 'href="/master/system/"')
        self.assertContains(response, 'fa-microchip')
        self.assertContains(response, 'src="/static/tatkal-pick-icon.svg"')

        self.client.force_login(self.admin)
        response = self.client.get(reverse('master_system'))
        self.assertEqual(response.status_code, 302)

    @patch('masteradmin.sysviews.system.snapshot')
    def test_monitor_endpoint_and_report_return_snapshot(self, collect_snapshot):
        snapshot = {'cpu': {'percent': 14.2}, 'alerts': []}
        collect_snapshot.return_value = snapshot
        self.client.force_login(self.master)

        data_response = self.client.get(reverse('master_system_data'))
        self.assertEqual(data_response.status_code, 200)
        self.assertEqual(data_response.json(), snapshot)

        report_response = self.client.get(reverse('master_system_report'))
        self.assertEqual(report_response.status_code, 200)
        self.assertIn('attachment;', report_response['Content-Disposition'])
        self.assertEqual(report_response.json(), snapshot)
