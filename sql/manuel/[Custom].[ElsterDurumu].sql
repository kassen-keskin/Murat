CREATE view [Custom].[ElsterDurumu] as 
SELECT KEF255.kKunde,
	(KEF255.cWertVarchar) as [ElsterDurumu]
FROM [Kunde].[tKundeEigenesFeld] 	as KEF255 with(nolock) 
where 1 = 1
and KEF255.cWertVarchar is not null		
and KEF255.kAttribut = 255
GO


