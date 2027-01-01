from django.core import mail
from django.template.loader import get_template
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase

from web.core.mail import send_template_mail
from web.core.utils import get_safe_url


class SendTemplateMailTestCase(SimpleTestCase):
    def send(self, context=None, **kwargs):
        send_template_mail(
            'Omslagroute - test',
            'cases/mail/case_delete_request_revoke.txt',
            context or {'user': {'username': 'a@example.com'}},
            ['b@example.com'],
            **kwargs
        )
        message = mail.outbox[-1]
        return message, message.body, message.alternatives[0][0]

    def test_sends_plain_text_and_html(self):
        message, text, html = self.send()

        self.assertEqual(message.subject, 'Omslagroute - test')
        self.assertEqual(message.to, ['b@example.com'])
        self.assertIn('ongedaan gemaakt door a@example.com.', text)
        self.assertIn('ongedaan gemaakt door a@example.com.', html)
        self.assertEqual(message.alternatives[0][1], 'text/html')

    def test_signature_follows_the_style_guide(self):
        _, text, html = self.send()

        self.assertRegex(html, r'<strong style="color:\s*#ec0000;?">Gemeente Amsterdam</strong')
        self.assertIn('Gemeente Amsterdam\nOmslagroute', text)

    def test_html_loads_nothing_external(self):
        _, _, html = self.send(link_text='Bekijken', link_url='https://example.com/')

        self.assertNotIn('<img', html)
        self.assertNotIn('<link', html)
        self.assertNotIn('<script', html)
        self.assertNotIn('url(', html)

    def test_free_text_is_escaped_in_html_only(self):
        _, text, html = self.send({
            'user': {'username': 'a@example.com'},
            'delete_request_revoke_message': "<b>O'Brien</b>\ntweede regel",
        })

        self.assertIn("<b>O'Brien</b>\ntweede regel", text)
        self.assertNotIn('<b>O', html)
        self.assertIn('&lt;b&gt;O&#x27;Brien&lt;/b&gt;<br>tweede regel', html)

    def test_link_shows_the_url_with_login_note(self):
        _, text, html = self.send(link_text='Bekijken', link_url='https://example.com/1/')

        self.assertIn('Bekijken:\nhttps://example.com/1/', text)
        self.assertIn('Bekijken:', html)
        self.assertIn('<a href="https://example.com/1/"', html)
        self.assertIn('>https://example.com/1/</a>', html)
        self.assertIn('Je moet ingelogd zijn', html)
        self.assertIn('Je moet ingelogd zijn', text)

    def test_login_note_is_optional(self):
        _, text, html = self.send(
            link_text='Bekijken', link_url='https://example.com/', login_required=False
        )

        self.assertNotIn('Je moet ingelogd zijn', text)
        self.assertNotIn('Je moet ingelogd zijn', html)

    def test_without_link(self):
        _, text, html = self.send()

        self.assertNotIn('Je moet ingelogd zijn', text)
        self.assertNotIn('<a href', html)

    def test_all_mail_templates_exist(self):
        for name in (
            'cases/mail/case_address_changed.txt',
            'cases/mail/case_delete_request.txt',
            'cases/mail/case_delete_request_revoke.txt',
            'cases/mail/case_link.txt',
            'cases/mail/case_status_to_pb.txt',
            'cases/mail/invated_removed.txt',
            'cases/mail/invite.txt',
            'cases/mail/validate_case.txt',
            'feedback/mail/feedback.txt',
            'mail/test.txt',
            'users/mail/gebruikers_beheerders_new_user.txt',
            'users/mail/to_new_user.txt',
        ):
            get_template(name)


class SafeUrlTestCase(TestCase):
    unsafe_urls = (
        'javascript:alert(1)',
        'JaVaScRiPt:alert(1)',
        'https://evil.example/',
        '//evil.example/',
        '/\\evil.example/',
        'data:text/html,test',
    )

    def test_urls_of_this_site_are_allowed(self):
        request = RequestFactory().get('/')

        for url in ('/clienten/', '/clienten/?a=b#c', 'http://testserver/clienten/'):
            self.assertEqual(get_safe_url(request, url, '/'), url)

    def test_other_urls_give_the_default(self):
        request = RequestFactory().get('/')

        for url in self.unsafe_urls + ('', None):
            self.assertEqual(get_safe_url(request, url, '/'), '/')

    def test_iframe_param_only_redirects_to_this_site(self):
        for url in self.unsafe_urls:
            html = render_to_string('base.html', request=self.get_request(url))
            self.assertNotIn('window.parent.location', html)

        html = render_to_string('base.html', request=self.get_request('/clienten/'))
        self.assertIn("window.parent.location.href = '/clienten/?iframe=true'", html)
        html = render_to_string('base.html', request=self.get_request('true'))
        self.assertIn('window.parent.location.reload', html)

    def get_request(self, iframe):
        from django.contrib.auth.models import AnonymousUser

        request = RequestFactory().get('/', {'iframe': iframe})
        request.user = AnonymousUser()
        return request
