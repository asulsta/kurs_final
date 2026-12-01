/*
  Безопасное создание учётных записей.
  Применить в базе Stud_SultanovAlan после исходного скрипта БД.
  Python-клиент передаёт отдельный случайный временный пароль параметром.
  Пароль не записывается в таблицу состояния и не хранится в процедуре.
*/
USE [Stud_SultanovAlan];
GO

ALTER PROCEDURE dbo.sp_CreateUserAccount
    @LoginName SYSNAME,
    @RoleName SYSNAME,
    @TemporaryPassword NVARCHAR(128)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @sql NVARCHAR(MAX), @err NVARCHAR(2000);
    DECLARE @isHead BIT =
        CASE WHEN IS_ROLEMEMBER(N'Role_Head') = 1
                   OR IS_ROLEMEMBER(N'Role_DBA') = 1
             THEN 1 ELSE 0 END;
    DECLARE @isLib BIT =
        CASE WHEN IS_ROLEMEMBER(N'Role_Librarian') = 1
             THEN 1 ELSE 0 END;

    IF @RoleName NOT IN (N'Role_Librarian', N'Role_Reader')
    BEGIN
        RAISERROR(N'Можно создавать только библиотекарей и читателей.', 16, 1);
        RETURN;
    END;

    IF @RoleName = N'Role_Librarian' AND @isHead = 0
    BEGIN
        RAISERROR(N'Нанимать библиотекарей может только заведующий.', 16, 1);
        RETURN;
    END;

    IF @RoleName = N'Role_Reader' AND @isHead = 0 AND @isLib = 0
    BEGIN
        RAISERROR(N'Недостаточно прав для создания читателя.', 16, 1);
        RETURN;
    END;

    IF @LoginName IS NULL OR LEN(@LoginName) NOT BETWEEN 3 AND 50
       OR @LoginName LIKE N'%[^A-Za-z0-9_.-]%'
    BEGIN
        RAISERROR(N'Логин: 3–50 символов, только латиница, цифры, _ . -', 16, 1);
        RETURN;
    END;

    IF @TemporaryPassword IS NULL
       OR LEN(@TemporaryPassword) < 16
       OR LEN(@TemporaryPassword) > 128
       OR @TemporaryPassword COLLATE Latin1_General_100_BIN2 NOT LIKE N'%[A-Z]%'
       OR @TemporaryPassword COLLATE Latin1_General_100_BIN2 NOT LIKE N'%[a-z]%'
       OR @TemporaryPassword COLLATE Latin1_General_100_BIN2 NOT LIKE N'%[0-9]%'
       OR @TemporaryPassword COLLATE Latin1_General_100_BIN2 NOT LIKE N'%[^A-Za-z0-9]%'
    BEGIN
        RAISERROR(N'Временный пароль не соответствует политике сложности.', 16, 1);
        RETURN;
    END;

    IF EXISTS (SELECT 1 FROM sys.server_principals WHERE name = @LoginName)
       OR DATABASE_PRINCIPAL_ID(@LoginName) IS NOT NULL
    BEGIN
        RAISERROR(N'Такой логин уже существует.', 16, 1);
        RETURN;
    END;

    BEGIN TRY
        SET @sql =
            N'CREATE LOGIN ' + QUOTENAME(@LoginName)
            + N' WITH PASSWORD = N'''
            + REPLACE(@TemporaryPassword, N'''', N'''''')
            + N''', CHECK_POLICY = ON, CHECK_EXPIRATION = OFF, DEFAULT_DATABASE = '
            + QUOTENAME(DB_NAME()) + N';';
        EXEC sys.sp_executesql @sql;

        SET @sql =
            N'CREATE USER ' + QUOTENAME(@LoginName)
            + N' FOR LOGIN ' + QUOTENAME(@LoginName) + N';';
        EXEC sys.sp_executesql @sql;

        SET @sql =
            N'ALTER ROLE ' + QUOTENAME(@RoleName)
            + N' ADD MEMBER ' + QUOTENAME(@LoginName) + N';';
        EXEC sys.sp_executesql @sql;

        INSERT dbo.User_Password_State (LoginName, MustChange, CreatedBy)
        VALUES (@LoginName, 1, ORIGINAL_LOGIN());
    END TRY
    BEGIN CATCH
        SET @err = ERROR_MESSAGE();

        BEGIN TRY
            IF DATABASE_PRINCIPAL_ID(@LoginName) IS NOT NULL
            BEGIN
                SET @sql = N'DROP USER ' + QUOTENAME(@LoginName) + N';';
                EXEC sys.sp_executesql @sql;
            END;

            IF EXISTS (SELECT 1 FROM sys.server_principals WHERE name = @LoginName)
            BEGIN
                SET @sql = N'DROP LOGIN ' + QUOTENAME(@LoginName) + N';';
                EXEC sys.sp_executesql @sql;
            END;

            DELETE dbo.User_Password_State WHERE LoginName = @LoginName;
        END TRY
        BEGIN CATCH
            -- Не маскируем первоначальную ошибку создания.
        END CATCH;

        RAISERROR(N'Не удалось создать учётную запись: %s', 16, 1, @err);
    END CATCH;
END;
GO
