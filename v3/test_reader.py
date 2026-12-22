import unittest
from filing_reader import analyze,number,enrich
A='0000000001-26-000001'
R={'form':'4','filed':'20261216','cik':123}
def sample(note='',code='S',side='D'):
    return f"""ACCESSION NUMBER: {A}
CONFORMED SUBMISSION TYPE: 4
FILED AS OF DATE: 20261216
</SEC-HEADER><DOCUMENT><XML><ownershipDocument><issuerCik>123</issuerCik>
<documentType>4</documentType><periodOfReport>2026-12-16</periodOfReport><rptOwnerName>Test</rptOwnerName>
<nonDerivativeTransaction><transactionCode>{code}</transactionCode>
<transactionAcquiredDisposedCode><value>{side}</value></transactionAcquiredDisposedCode>
<securityTitle><value>Common</value></securityTitle><transactionShares><value>1200</value></transactionShares>
</nonDerivativeTransaction><footnote>{note}</footnote></ownershipDocument></XML></DOCUMENT>""".encode()

class Reader(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(analyze(A,R,sample())['kind'],'sale')
        self.assertEqual(analyze(A,R,sample('cover estimated taxes'))['kind'],'tax')
        self.assertEqual(analyze(A,R,sample('','P','A'))['kind'],'purchase')
        self.assertEqual(analyze(A,R,sample('','A','A'))['kind'],'award')
    def test_identity(self):
        for row in (dict(R,cik=2),dict(R,form='3'),dict(R,filed='20261215')):
            with self.assertRaises(ValueError):analyze(A,row,sample())
    def test_bad_side(self):
        with self.assertRaises(ValueError):analyze(A,R,sample('','P','D'))
    def test_price(self):
        self.assertEqual(number('.3812'),'0.3812')
    def test_retry(self):
        d={'rows':{A:dict(R)}}
        enrich(d,lambda a,r:b'')
        self.assertNotIn('analysis',d['rows'][A])
        enrich(d,lambda a,r:sample())
        self.assertEqual(d['rows'][A]['analysis']['kind'],'sale')
        enrich(d,lambda a,r:b'')
        self.assertEqual(d['rows'][A]['attempts'],1)
    def test_amendment(self):
        raw=sample('','P','A').replace(b'TYPE: 4',b'TYPE: 4/A').replace(b'>4<',b'>4/A<').replace(b'<transactionCode>',b'<transactionDate><value>2026-12-10</value></transactionDate><transactionCode>')
        self.assertEqual(analyze(A,dict(R,form='4/A'),raw)['kind'],'amend73')
    def test_schedules(self):
        for form in ['SCHEDULE 13D','SCHEDULE 13D/A','SCHEDULE 13G','SCHEDULE 13G/A']:
            tag,date,qty,pct=('coverPageHeaderReportingPersonDetails','eventDateRequiresFilingThisStatement','reportingPersonBeneficiallyOwnedAggregateNumberOfShares','classPercent') if '13G' in form else ('reportingPersonInfo','dateOfEvent','aggregateAmountOwned','percentOfClass')
            person=f'<{tag}><reportingPersonName>Test</reportingPersonName><{qty}>1200.00</{qty}><{pct}>2.5</{pct}></{tag}>'
            raw=sample().split(b'<XML>')[0].replace(b'TYPE: 4',b'TYPE: '+form.encode())+f'<XML><edgarSubmission xmlns="test"><submissionType>{form}</submissionType><issuerCik>123</issuerCik><{date}>12/15/2026</{date}>{person}{person}<date5PercentOwnership>ceased to be</date5PercentOwnership><transactionPurpose>no recent sales</transactionPurpose></edgarSubmission></XML></DOCUMENT>'.encode()
            r=dict(R,form=form)
            result=analyze(A,r,raw)
            self.assertEqual(result['kind'],'stake73')
            self.assertEqual(result['facts'][1:],[['Test','1,200주 · 2.5%']]*2)
            for bad in [raw.replace(b'2.5',b'110'),raw.replace(b'>123<',b'>987<'),raw.replace(b'>1200.00<',b'><')]:
                with self.assertRaises(ValueError):analyze(A,r,bad)
